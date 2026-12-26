"""Mac M5 local RAM-backed inference runtime manager (Mode A).

Guarantees:
- Never intentionally writes persistent model weights to SSD (repo, home, caches, or /tmp).
- Uses macOS RAM disk (diskutil image attach --noMount, falling back to hdiutil if needed).
- Verifies SHA-256 over parallel HTTPS Range streams before starting llama-server (-ngl 99).
- Performs pre-flight memory check including measured RAM-disk buffering multiplier.
- Monitors unified memory, swap usage, and process RSS; cleanly detaches on unload/error/cancel.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import json
import logging
import os
import pathlib
import platform
import plistlib
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Callable, Iterator

import httpx
import psutil

from modelvault_cli.config import ClientConfig, load_api_key, runtime_state_path

logger = logging.getLogger(__name__)

_RAM_DISK_VOL_PREFIX = "MV_RAMDISK_"
_OWNER_SENTINEL_NAME = ".modelvault_ramdisk_owner"
_DEV_DISK_RE = re.compile(r"^/dev/disk([0-9]+)$")
_ALLOWED_RAMDISK_PROTOCOLS = frozenset({"Disk Image", "Virtual Interface"})


def find_mac_llama_binary(configured: str = "") -> str | None:
    if configured and pathlib.Path(configured).is_file():
        return configured
    # Check standard PATH first.
    found = shutil.which("llama-server")
    if found:
        return found
    return None


def get_mac_memory_snapshot() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    swap_used_mb = None
    mem_free_pct = None
    if platform.system() == "Darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()
            m = re.search(r"used\s*=\s*([0-9.]+)M", out)
            if m:
                swap_used_mb = float(m.group(1))
        except Exception:
            pass
        try:
            out = subprocess.check_output(["memory_pressure", "-Q"], text=True)
            m = re.search(r"free percentage:\s*([0-9]+)%", out)
            if m:
                mem_free_pct = float(m.group(1))
        except Exception:
            pass
    return {
        "total_bytes": vm.total,
        "available_bytes": vm.available,
        "used_bytes": vm.used,
        "percent": vm.percent,
        "swap_used_mb": swap_used_mb,
        "mem_free_pct": mem_free_pct,
    }


def detect_metal_device(llama_bin: str) -> str:
    try:
        out = subprocess.check_output([llama_bin, "--list-devices"], stderr=subprocess.STDOUT, text=True, timeout=10)
        for line in out.splitlines():
            if "MTL" in line or "Metal" in line:
                return line.strip()
    except Exception:
        pass
    return ""


def check_preflight_memory(model_size_bytes: int, cfg: ClientConfig, context_size: int = 2048) -> tuple[bool, int, int, str]:
    snap = get_mac_memory_snapshot()
    kv_bytes = max(64 * 1024 * 1024, context_size * 64 * 1024)
    est_bytes = int(model_size_bytes * cfg.ram_disk_multiplier) + kv_bytes + (256 * 1024 * 1024) + cfg.mac_memory_reserve_bytes
    avail = snap["available_bytes"]
    if snap["mem_free_pct"] is not None and snap["mem_free_pct"] < 15.0:
        return False, est_bytes, avail, f"Mac memory pressure is critical ({snap['mem_free_pct']:.0f}% free)."
    if est_bytes > avail:
        return False, est_bytes, avail, (
            f"Estimated peak memory ({est_bytes / 1024**3:.2f} GiB incl. RAM-disk buffering) "
            f"exceeds available memory ({avail / 1024**3:.2f} GiB)."
        )
    return True, est_bytes, avail, "OK"


def _get_diskutil_info(target: str) -> dict[str, Any]:
    raw = subprocess.check_output(["diskutil", "info", "-plist", target], stderr=subprocess.PIPE, timeout=10)
    data = plistlib.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Unexpected diskutil plist structure")
    return data


def _verify_ram_disk_ownership(
    dev: str,
    *,
    expected_volume: str = "",
    expected_token: str = "",
) -> tuple[bool, str]:
    """Fail-closed ownership check before ever detaching a /dev/diskN device."""
    m = _DEV_DISK_RE.match(dev or "")
    if not m:
        return False, f"Invalid disk device identifier {dev!r}."
    if not expected_volume or not expected_volume.startswith(_RAM_DISK_VOL_PREFIX):
        return False, f"Missing or non-ModelVault volume label {expected_volume!r}; manual recovery required."
    if not expected_token or len(expected_token) < 16:
        return False, "Missing ownership token; cannot prove ModelVault owns this disk. Manual recovery required."

    mount_dir = pathlib.Path("/Volumes") / expected_volume
    if mount_dir.parent != pathlib.Path("/Volumes") or not mount_dir.is_dir():
        return False, f"Expected mount point {mount_dir} not found; manual recovery required."

    try:
        whole = _get_diskutil_info(dev)
        vol = _get_diskutil_info(str(mount_dir))
    except Exception as exc:
        return False, f"Unable to inspect {dev} / {mount_dir} via diskutil ({exc}); manual recovery required."

    whole_id = str(whole.get("DeviceIdentifier") or "")
    vol_id = str(vol.get("DeviceIdentifier") or "")
    if not whole_id or (vol_id != whole_id and not vol_id.startswith(f"{whole_id}s")):
        return False, f"Device mismatch: {dev} ({whole_id}) does not match {mount_dir} ({vol_id}); manual recovery required."

    if whole.get("Internal") is not False:
        return False, f"Refusing to detach internal disk {dev}; manual recovery required."
    if whole.get("Ejectable") is not True:
        return False, f"Refusing to detach non-ejectable disk {dev}; manual recovery required."
    if whole.get("VirtualOrPhysical") != "Virtual":
        return False, f"Refusing to detach non-virtual disk {dev} ({whole.get('VirtualOrPhysical')}); manual recovery required."
    if whole.get("BusProtocol") not in _ALLOWED_RAMDISK_PROTOCOLS:
        return False, f"Refusing to detach disk {dev} with protocol {whole.get('BusProtocol')!r}; manual recovery required."
    if vol.get("VolumeName") != expected_volume:
        return False, f"Volume name mismatch on {mount_dir} (found {vol.get('VolumeName')!r}); manual recovery required."

    sentinel = mount_dir / _OWNER_SENTINEL_NAME
    if not sentinel.is_file() or sentinel.is_symlink():
        return False, f"Ownership sentinel missing or symlinked at {sentinel}; manual recovery required."
    try:
        meta = json.loads(sentinel.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"Unreadable ownership sentinel at {sentinel} ({exc}); manual recovery required."

    if meta.get("owner") != "modelvault":
        return False, f"Sentinel owner mismatch at {sentinel}; manual recovery required."
    actual_token = str(meta.get("owner_token") or "")
    if not hmac.compare_digest(actual_token, expected_token):
        return False, f"Ownership token mismatch for {dev} ({expected_volume}); manual recovery required."

    return True, "verified"


def _verify_virtual_ram_disk_device(dev: str, *, expected_volume: str = "", formatted: bool = False) -> tuple[bool, str]:
    """Verify a newly attached (possibly unformatted/no-sentinel) virtual RAM disk before rollback detach."""
    if not _DEV_DISK_RE.match(dev or ""):
        return False, f"Invalid disk device identifier {dev!r}; manual recovery required."
    try:
        whole = _get_diskutil_info(dev)
    except Exception as exc:
        return False, f"Unable to inspect {dev} via diskutil ({exc}); manual recovery required."
    if whole.get("Internal") is not False:
        return False, f"Refusing rollback detach of internal disk {dev}; manual recovery required."
    if whole.get("Ejectable") is not True:
        return False, f"Refusing rollback detach of non-ejectable disk {dev}; manual recovery required."
    if whole.get("VirtualOrPhysical") != "Virtual":
        return False, f"Refusing rollback detach of non-virtual disk {dev} ({whole.get('VirtualOrPhysical')}); manual recovery required."
    if whole.get("BusProtocol") not in _ALLOWED_RAMDISK_PROTOCOLS:
        return False, f"Refusing rollback detach of disk {dev} with protocol {whole.get('BusProtocol')!r}; manual recovery required."
    if not formatted:
        if str(whole.get("VolumeName") or "") or str(whole.get("MountPoint") or ""):
            return False, f"Refusing rollback detach of already-named/mounted disk {dev}; manual recovery required."
        return True, "verified_unformatted_ramdisk"

    if not expected_volume or not expected_volume.startswith(_RAM_DISK_VOL_PREFIX):
        return False, f"Invalid expected volume {expected_volume!r}; manual recovery required."
    mount_dir = pathlib.Path("/Volumes") / expected_volume
    if mount_dir.parent != pathlib.Path("/Volumes") or not mount_dir.is_dir():
        return False, f"Expected mount point {mount_dir} missing during rollback; manual recovery required."
    try:
        vol = _get_diskutil_info(str(mount_dir))
    except Exception as exc:
        return False, f"Unable to inspect {mount_dir} via diskutil ({exc}); manual recovery required."
    whole_id = str(whole.get("DeviceIdentifier") or "")
    vol_id = str(vol.get("DeviceIdentifier") or "")
    if not whole_id or (vol_id != whole_id and not vol_id.startswith(f"{whole_id}s")):
        return False, f"Device mismatch during rollback: {dev} ({whole_id}) != {mount_dir} ({vol_id}); manual recovery required."
    if vol.get("VolumeName") != expected_volume:
        return False, f"Volume name mismatch during rollback ({vol.get('VolumeName')!r}); manual recovery required."
    return True, "verified_formatted_ramdisk"


def _create_ram_disk(size_mb: int, vol_name: str = "", owner_token: str = "") -> tuple[str, pathlib.Path, str, str]:
    volume = vol_name or f"{_RAM_DISK_VOL_PREFIX}{secrets.token_hex(4).upper()}"
    token = owner_token or secrets.token_hex(16)
    sectors = size_mb * 2048
    # Prefer modern diskutil command on macOS 27+; fall back to hdiutil if unsupported.
    try:
        out = subprocess.check_output(
            ["diskutil", "image", "attach", "--noMount", f"ram://{sectors}"],
            stderr=subprocess.STDOUT, text=True,
        )
    except subprocess.CalledProcessError:
        out = subprocess.check_output(["hdiutil", "attach", "-nomount", f"ram://{sectors}"], text=True)
    m = re.search(r"(/dev/disk\d+)", out)
    if not m:
        raise RuntimeError(f"Could not parse RAM disk device from output: {out!r}")
    dev = m.group(1)
    formatted = False
    sentinel_written = False
    try:
        subprocess.run(["diskutil", "erasevolume", "HFS+", volume, dev], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        formatted = True
        mount_dir = pathlib.Path("/Volumes") / volume
        sentinel = mount_dir / _OWNER_SENTINEL_NAME
        sentinel.write_text(json.dumps({"owner": "modelvault", "owner_token": token, "volume": volume}), encoding="utf-8")
        sentinel_written = True
        return dev, mount_dir, volume, token
    except BaseException as exc:
        if sentinel_written:
            detached, detail = _detach_ram_disk(dev, expected_volume=volume, expected_token=token)
        else:
            ok, reason = _verify_virtual_ram_disk_device(dev, expected_volume=volume, formatted=formatted)
            if ok:
                proc = subprocess.run(["hdiutil", "detach", "-force", dev], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                detached = proc.returncode == 0
                detail = "detached" if detached else f"hdiutil detach failed ({proc.returncode}): {(proc.stderr or proc.stdout or '').strip()}"
            else:
                detached, detail = False, reason
        if not detached:
            logger.error("RAM-disk creation failed and safe rollback was skipped/failed for %s (%s): %s. Manual recovery required.", dev, volume, detail)
            raise RuntimeError(
                f"RAM-disk setup failed ({exc}); rollback NOT performed for {dev} ({volume}): {detail}. Manual recovery required."
            ) from exc
        raise


def _detach_ram_disk(dev: str, *, expected_volume: str = "", expected_token: str = "") -> tuple[bool, str]:
    if not dev:
        return False, "No device recorded."
    ok, reason = _verify_ram_disk_ownership(dev, expected_volume=expected_volume, expected_token=expected_token)
    if not ok:
        logger.warning("Skipping detach of %s: %s", dev, reason)
        return False, reason
    proc = subprocess.run(["hdiutil", "detach", "-force", dev], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        logger.warning("Detach failed for verified RAM disk %s: %s", dev, err)
        return False, f"hdiutil detach failed ({proc.returncode}): {err}"
    return True, "detached"


def download_parallel_range(
    *,
    url: str,
    headers: dict[str, str],
    verify: bool | str,
    dest_path: pathlib.Path,
    total_size: int,
    expected_sha256: str,
    streams: int = 4,
    progress_cb: Callable[[int, int, float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    with dest_path.open("wb") as fh:
        fh.truncate(total_size)

    chunk_size = max(1, (total_size + streams - 1) // streams)
    ranges = []
    for i in range(streams):
        s = i * chunk_size
        e = min(total_size - 1, s + chunk_size - 1)
        if s <= e:
            ranges.append((s, e))

    lock = threading.Lock()
    done_bytes = 0
    t0 = time.perf_counter()

    def worker(start: int, end: int) -> int:
        nonlocal done_bytes
        written = 0
        with httpx.Client(verify=verify, timeout=httpx.Timeout(300.0, connect=5.0)) as client:
            req_headers = {**headers, "Range": f"bytes={start}-{end}"}
            with client.stream("GET", url, headers=req_headers) as resp:
                if resp.status_code != 206:
                    raise RuntimeError(f"Expected HTTP 206 for Range {start}-{end}, got {resp.status_code}")
                with dest_path.open("r+b") as fh:
                    fh.seek(start)
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        if cancel_event and cancel_event.is_set():
                            raise RuntimeError("Transfer cancelled.")
                        fh.write(chunk)
                        n = len(chunk)
                        written += n
                        with lock:
                            done_bytes += n
                            elapsed = max(0.001, time.perf_counter() - t0)
                            if progress_cb:
                                progress_cb(done_bytes, total_size, done_bytes / elapsed)
        return written

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(ranges)) as ex:
        futs = [ex.submit(worker, s, e) for s, e in ranges]
        total_written = sum(f.result() for f in futs)

    elapsed_s = time.perf_counter() - t0
    h = hashlib.sha256()
    with dest_path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            h.update(chunk)
    actual_sha = h.hexdigest()
    if expected_sha256 and actual_sha != expected_sha256:
        raise RuntimeError(f"SHA-256 mismatch! expected={expected_sha256} actual={actual_sha}")

    return {
        "bytes": total_written,
        "elapsed_s": round(elapsed_s, 3),
        "mbytes_per_s": round((total_written / (1024 * 1024)) / max(elapsed_s, 0.001), 2),
        "sha256": actual_sha,
        "sha256_verified": bool(expected_sha256 and actual_sha == expected_sha256),
    }


def _save_manual_recovery_state(state: dict[str, Any], reason: str) -> None:
    updated = {
        **state,
        "status": "manual_recovery_required",
        "manual_recovery_required": True,
        "last_recovery_error": reason,
    }
    save_runtime_state(updated)


def load_runtime_state() -> dict[str, Any] | None:
    p = runtime_state_path()
    if not p.is_file():
        return None
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
        pid = state.get("pid")
        if pid and psutil.pid_exists(pid) and not state.get("manual_recovery_required"):
            return state
        # PID exited unexpectedly — detach ONLY if ModelVault ownership is proven.
        ram_dev = state.get("ram_disk_device", "")
        if ram_dev:
            detached, reason = _detach_ram_disk(
                ram_dev,
                expected_volume=state.get("ram_disk_volume", ""),
                expected_token=state.get("ram_disk_owner_token", ""),
            )
            if not detached:
                logger.warning("Orphan recovery skipped for %s (%s). Preserving metadata for manual recovery.", ram_dev, reason)
                _save_manual_recovery_state(state, reason)
                return None
        clear_runtime_state()
    except Exception:
        pass
    return None


def save_runtime_state(state: dict[str, Any]) -> None:
    p = runtime_state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=2), encoding="utf-8")


def clear_runtime_state() -> None:
    p = runtime_state_path()
    if p.is_file():
        p.unlink()


def mac_load_model(
    cfg: ClientConfig,
    *,
    model_id: str,
    model_slug: str,
    file_id: str,
    total_size: int,
    expected_sha256: str,
    context_size: int = 2048,
    progress_cb: Callable[[int, int, float], None] | None = None,
) -> dict[str, Any]:
    if platform.system() != "Darwin":
        raise RuntimeError("Mode A RAM-disk Metal runtime is supported on macOS only.")
    llama_bin = find_mac_llama_binary(cfg.llama_server_bin)
    if not llama_bin:
        raise RuntimeError("llama-server binary not found. Set llama_server_bin via `modelvault server connect` or install llama.cpp.")

    ok, est, avail, msg = check_preflight_memory(total_size, cfg, context_size)
    if not ok:
        raise RuntimeError(f"Pre-flight memory check failed: {msg}")

    # Clean up any previously loaded Mac-local model first.
    mac_unload_model()

    # Reserve RAM disk with 25% filesystem headroom (minimum +128 MiB).
    size_mb = max(128, int((total_size / (1024 * 1024)) * 1.25) + 128)
    swap_before = get_mac_memory_snapshot()["swap_used_mb"]
    ram_dev = ""
    ram_vol = ""
    ram_token = ""
    proc: subprocess.Popen[bytes] | None = None
    cancel_event = threading.Event()
    is_main_thread = threading.current_thread() is threading.main_thread()
    prev_sigint = None
    prev_sigterm = None

    def _handle_interrupt(signum: int, _frame: Any) -> None:
        cancel_event.set()
        raise KeyboardInterrupt(f"Interrupted by signal {signum}")

    if is_main_thread:
        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, _handle_interrupt)
        signal.signal(signal.SIGTERM, _handle_interrupt)

    try:
        ram_dev, mount_dir, ram_vol, ram_token = _create_ram_disk(size_mb)
        target_file = mount_dir / f"{model_slug}.gguf"
        url = f"{cfg.server_url.rstrip('/')}/api/v1/models/{model_id}/files/{file_id}"
        api_key = load_api_key()
        verify: bool | str = cfg.ca_cert_path if (cfg.verify_tls and cfg.ca_cert_path) else cfg.verify_tls

        transfer = download_parallel_range(
            url=url,
            headers={"Authorization": f"Bearer {api_key}"},
            verify=verify,
            dest_path=target_file,
            total_size=total_size,
            expected_sha256=expected_sha256,
            streams=cfg.transfer_streams,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

        t_load = time.perf_counter()
        cors_list = ["http://127.0.0.1:5173", "http://localhost:5173"]
        if cfg.server_url:
            srv_origin = cfg.server_url.rstrip("/")
            if srv_origin not in cors_list:
                cors_list.append(srv_origin)
        proc = subprocess.Popen(
            [
                llama_bin,
                "-m", str(target_file),
                "--host", "127.0.0.1",
                "--port", str(cfg.mac_local_port),
                "--cors-origins", ",".join(cors_list),
                "-c", str(context_size),
                "-ngl", "99",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base_local = f"http://127.0.0.1:{cfg.mac_local_port}"
        ready = False
        while time.perf_counter() - t_load < 90.0:
            if cancel_event.is_set():
                raise KeyboardInterrupt("Load cancelled")
            if proc.poll() is not None:
                raise RuntimeError(f"Local llama-server exited early with code {proc.returncode}")
            try:
                r = httpx.get(f"{base_local}/health", timeout=1.0)
                if r.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        if not ready:
            raise RuntimeError("Timed out waiting for local llama-server /health.")

        load_s = round(time.perf_counter() - t_load, 3)
        rss_bytes = psutil.Process(proc.pid).memory_info().rss
        snap_after = get_mac_memory_snapshot()
        state = {
            "mode": "mac-local",
            "model_id": model_id,
            "model_slug": model_slug,
            "file_id": file_id,
            "model_size_bytes": total_size,
            "sha256": expected_sha256,
            "pid": proc.pid,
            "port": cfg.mac_local_port,
            "ram_disk_device": ram_dev,
            "ram_disk_volume": ram_vol,
            "ram_disk_owner_token": ram_token,
            "ram_disk_mb": size_mb,
            "metal_device": detect_metal_device(llama_bin),
            "transfer": transfer,
            "load_time_s": load_s,
            "process_rss_bytes": rss_bytes,
            "swap_before_mb": swap_before,
            "swap_after_mb": snap_after["swap_used_mb"],
            "mem_free_pct": snap_after["mem_free_pct"],
            "persistent_copy": False,
        }
        save_runtime_state(state)
        return state
    except BaseException:
        cancel_event.set()
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if ram_dev:
            detached, detach_detail = _detach_ram_disk(
                ram_dev, expected_volume=ram_vol, expected_token=ram_token
            )
            if detached:
                clear_runtime_state()
            else:
                logger.error(
                    "mac_load_model failed and RAM-disk detach failed for %s (%s): %s. Preserving manual-recovery state.",
                    ram_dev, ram_vol, detach_detail,
                )
                _save_manual_recovery_state(
                    {
                        "mode": "mac-local",
                        "model_id": model_id,
                        "model_slug": model_slug,
                        "file_id": file_id,
                        "model_size_bytes": total_size,
                        "ram_disk_device": ram_dev,
                        "ram_disk_volume": ram_vol,
                        "ram_disk_owner_token": ram_token,
                        "ram_disk_mb": size_mb,
                        "pid": proc.pid if (proc is not None and proc.poll() is None) else None,
                    },
                    detach_detail,
                )
        else:
            clear_runtime_state()
        raise
    finally:
        if is_main_thread:
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)
            if prev_sigterm is not None:
                signal.signal(signal.SIGTERM, prev_sigterm)


def mac_unload_model() -> dict[str, Any]:
    p = runtime_state_path()
    stopped = False
    state: dict[str, Any] = {}
    ram_dev = ""
    ram_vol = ""
    ram_token = ""
    if p.is_file():
        try:
            state = json.loads(p.read_text(encoding="utf-8"))
            pid = state.get("pid")
            ram_dev = state.get("ram_disk_device", "")
            ram_vol = state.get("ram_disk_volume", "")
            ram_token = state.get("ram_disk_owner_token", "")
            if pid and psutil.pid_exists(pid):
                try:
                    os.kill(pid, signal.SIGTERM)
                    psutil.Process(pid).wait(timeout=8)
                except (OSError, psutil.Error):
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                stopped = True
        except Exception:
            pass
    detached = False
    detach_detail = "no_device"
    if ram_dev:
        detached, detach_detail = _detach_ram_disk(ram_dev, expected_volume=ram_vol, expected_token=ram_token)
    if ram_dev and not detached:
        _save_manual_recovery_state(state, detach_detail)
    else:
        clear_runtime_state()
    return {
        "unloaded": stopped or detached,
        "detached_device": ram_dev if detached else None,
        "detach_status": detach_detail,
        "manual_recovery_required": bool(ram_dev and not detached),
    }


def mac_chat_stream(cfg: ClientConfig, payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    state = load_runtime_state()
    if not state:
        raise RuntimeError("No model is loaded in Mac-local RAM runtime.")
    url = f"http://127.0.0.1:{state['port']}/v1/chat/completions"
    body = {**payload, "stream": True}
    with httpx.Client(timeout=httpx.Timeout(180.0, connect=3.0)) as client:
        with client.stream("POST", url, json=body) as resp:
            if resp.status_code != 200:
                resp.read()
                raise RuntimeError(f"Local inference error ({resp.status_code}): {resp.text}")
            for line in resp.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    break
                yield json.loads(data)
