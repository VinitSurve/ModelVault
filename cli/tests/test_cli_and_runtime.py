"""Unit tests for ModelVault CLI config, parallel Range download, pre-flight, and commands."""

from __future__ import annotations

import hashlib
import json
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from typer.testing import CliRunner

from modelvault_cli.client import ModelVaultClient, ModelVaultClientError
from modelvault_cli.config import ClientConfig
from modelvault_cli.mac_runtime import check_preflight_memory, download_parallel_range
from modelvault_cli.main import app


def test_config_strips_secret_fields(tmp_path: pathlib.Path, monkeypatch):
    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({
        "server_url": "https://127.0.0.1:8443",
        "api_key": "mv_live_should_never_load",
        "transfer_streams": 4,
    }), encoding="utf-8")
    loaded = ClientConfig.load()
    assert loaded.server_url == "https://127.0.0.1:8443"
    assert not hasattr(loaded, "api_key")


def test_preflight_rejects_oversized_model():
    cfg = ClientConfig(ram_disk_multiplier=2.4, mac_memory_reserve_bytes=2 * 1024**3)
    ok, est, avail, msg = check_preflight_memory(50 * 1024**3, cfg, context_size=2048)
    assert ok is False
    assert est > avail
    assert "exceeds available memory" in msg or "critical" in msg


def test_parallel_range_download_and_sha_check(tmp_path: pathlib.Path):
    payload = (b"ModelVault-Range-Test-Block-" * 50000)
    expected_sha = hashlib.sha256(payload).hexdigest()

    class RangeHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            rng = self.headers.get("Range", "")
            assert rng.startswith("bytes=")
            s_s, e_s = rng[6:].split("-")
            s, e = int(s_s), int(e_s)
            data = payload[s : e + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {s}-{e}/{len(payload)}")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        dest = tmp_path / "model.bin"
        res = download_parallel_range(
            url=f"http://127.0.0.1:{port}/file",
            headers={},
            verify=False,
            dest_path=dest,
            total_size=len(payload),
            expected_sha256=expected_sha,
            streams=4,
        )
        assert res["sha256_verified"] is True
        assert dest.read_bytes() == payload

        # Wrong SHA-256 must fail explicitly
        dest2 = tmp_path / "bad.bin"
        with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
            download_parallel_range(
                url=f"http://127.0.0.1:{port}/file",
                headers={},
                verify=False,
                dest_path=dest2,
                total_size=len(payload),
                expected_sha256="0" * 64,
                streams=2,
            )
    finally:
        srv.shutdown()
        srv.server_close()


def test_offline_error_handling():
    cfg = ClientConfig(server_url="http://127.0.0.1:19999", connect_timeout_s=1.0)
    client = ModelVaultClient(cfg, api_key="mv_live_dummy_key")
    with pytest.raises(ModelVaultClientError) as exc:
        client.health()
    assert exc.value.code in ("server_offline", "timeout")


def test_cli_status_and_doctor(tmp_path: pathlib.Path, monkeypatch):
    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("MODELVAULT_API_KEY", raising=False)
    runner = CliRunner()
    res = runner.invoke(app, ["status", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert data["server_online"] is False
    doc = runner.invoke(app, ["doctor"])
    assert doc.exit_code == 1


def test_mac_load_cleans_up_on_keyboard_interrupt(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(mr.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mr, "find_mac_llama_binary", lambda _="": "/fake/llama-server")
    monkeypatch.setattr(mr, "check_preflight_memory", lambda *a, **kw: (True, 1024, 10**9, "OK"))
    monkeypatch.setattr(mr, "mac_unload_model", lambda: {"unloaded": False, "detached_device": None})
    monkeypatch.setattr(mr, "_create_ram_disk", lambda size_mb: ("/dev/disk99", tmp_path, "MV_RAMDISK_TEST01", "a" * 32))
    monkeypatch.setattr(mr, "load_api_key", lambda: "mv_test_dummy")
    monkeypatch.setattr(mr, "get_mac_memory_snapshot", lambda: {"total_bytes": 16 * 1024**3, "available_bytes": 8 * 1024**3, "used_bytes": 8 * 1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0})

    detached = []
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev, **kw: (detached.append((dev, kw.get("expected_volume"), kw.get("expected_token"))), (True, "detached"))[1])

    def raise_interrupt(**kw):
        assert kw.get("cancel_event") is not None
        raise KeyboardInterrupt("Simulated Ctrl+C")

    monkeypatch.setattr(mr, "download_parallel_range", raise_interrupt)

    with pytest.raises(KeyboardInterrupt):
        mr.mac_load_model(
            ClientConfig(server_url="https://127.0.0.1:8443"),
            model_id="m1",
            model_slug="test-model",
            file_id="f1",
            total_size=1024,
            expected_sha256="a" * 64,
        )
    assert detached == [("/dev/disk99", "MV_RAMDISK_TEST01", "a" * 32)]
    assert not (tmp_path / "mac_runtime_state.json").exists()


def test_download_cancel_event_aborts_transfer(tmp_path: pathlib.Path):
    payload = b"X" * 2048
    cancel = threading.Event()
    cancel.set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-{len(payload)-1}/{len(payload)}")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with pytest.raises(RuntimeError, match="cancelled"):
            download_parallel_range(
                url=f"http://127.0.0.1:{port}/file",
                headers={},
                verify=False,
                dest_path=tmp_path / "cancelled.bin",
                total_size=len(payload),
                expected_sha256="",
                streams=1,
                cancel_event=cancel,
            )
    finally:
        srv.shutdown()
        srv.server_close()


def test_dead_pid_state_checks_ownership_before_detach(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    state_file = tmp_path / "mac_runtime_state.json"
    state_file.write_text(json.dumps({
        "pid": 99999999,
        "ram_disk_device": "/dev/disk88",
        "ram_disk_volume": "MV_RAMDISK_ABCD1234",
        "ram_disk_owner_token": "t" * 32,
    }), encoding="utf-8")
    calls = []
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev, **kw: (calls.append((dev, kw)), (True, "detached"))[1])
    monkeypatch.setattr(mr.psutil, "pid_exists", lambda _pid: False)

    assert mr.load_runtime_state() is None
    assert len(calls) == 1
    assert calls[0][0] == "/dev/disk88"
    assert calls[0][1]["expected_volume"] == "MV_RAMDISK_ABCD1234"
    assert calls[0][1]["expected_token"] == "t" * 32
    assert not state_file.exists()


def test_ownership_verification_rejects_unrelated_and_reused_disks(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    fake_volumes = tmp_path / "Volumes"
    vol_name = "MV_RAMDISK_DEADBEEF"
    mount_dir = fake_volumes / vol_name
    mount_dir.mkdir(parents=True)
    token = "0123456789abcdef0123456789abcdef"

    # Point Path("/Volumes") / vol_name to our temp directory
    real_path = mr.pathlib.Path
    def patched_path(p):
        if p == "/Volumes":
            return fake_volumes
        return real_path(p)
    monkeypatch.setattr(mr.pathlib, "Path", patched_path)

    run_calls = []
    monkeypatch.setattr(mr.subprocess, "run", lambda *a, **kw: run_calls.append(a))

    # 1. Invalid device names rejected
    for bad_dev in ("", "/dev/rdisk4", "disk4", "/dev/disk4;rm", "../disk4"):
        ok, _ = mr._detach_ram_disk(bad_dev, expected_volume=vol_name, expected_token=token)
        assert ok is False
    assert run_calls == []

    # 2. Internal APFS container (VirtualOrPhysical='Virtual' but Internal=True, Apple Fabric) -> REFUSED
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: {
        "DeviceIdentifier": "disk3",
        "VirtualOrPhysical": "Virtual",
        "BusProtocol": "Apple Fabric",
        "Internal": True,
        "Ejectable": False,
        "VolumeName": vol_name,
    })
    ok, reason = mr._detach_ram_disk("/dev/disk3", expected_volume=vol_name, expected_token=token)
    assert ok is False and "internal" in reason.lower()
    assert run_calls == []

    # 3. Reused external USB disk (Physical, USB) -> REFUSED
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: {
        "DeviceIdentifier": "disk4",
        "VirtualOrPhysical": "Physical",
        "BusProtocol": "USB",
        "Internal": False,
        "Ejectable": True,
        "VolumeName": "MY_BACKUP",
    })
    ok, reason = mr._detach_ram_disk("/dev/disk4", expected_volume=vol_name, expected_token=token)
    assert ok is False and "non-virtual" in reason.lower()
    assert run_calls == []

    # 4. Virtual disk image with wrong DeviceIdentifier mapping -> REFUSED
    def mismatched(target):
        return {
            "DeviceIdentifier": "disk4" if target.startswith("/dev/") else "disk5",
            "VirtualOrPhysical": "Virtual",
            "BusProtocol": "Disk Image",
            "Internal": False,
            "Ejectable": True,
            "VolumeName": vol_name,
        }
    monkeypatch.setattr(mr, "_get_diskutil_info", mismatched)
    ok, reason = mr._detach_ram_disk("/dev/disk4", expected_volume=vol_name, expected_token=token)
    assert ok is False and "mismatch" in reason.lower()
    assert run_calls == []

    # 5. Matching virtual disk image, wrong sentinel token -> REFUSED
    good_info = {
        "DeviceIdentifier": "disk4",
        "VirtualOrPhysical": "Virtual",
        "BusProtocol": "Disk Image",
        "Internal": False,
        "Ejectable": True,
        "VolumeName": vol_name,
    }
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: good_info)
    (mount_dir / mr._OWNER_SENTINEL_NAME).write_text(json.dumps({"owner": "modelvault", "owner_token": "wrong" * 8}), encoding="utf-8")
    ok, reason = mr._detach_ram_disk("/dev/disk4", expected_volume=vol_name, expected_token=token)
    assert ok is False and "token mismatch" in reason.lower()
    assert run_calls == []

    # 6. Legacy state with missing ownership metadata -> mac_unload_model leaves disk untouched AND preserves recovery state
    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path / "cfg"))
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    legacy_state_file = cfg_dir / "mac_runtime_state.json"
    legacy_state_file.write_text(json.dumps({"pid": 99999999, "ram_disk_device": "/dev/disk4"}), encoding="utf-8")
    unload_res = mr.mac_unload_model()
    assert unload_res["detached_device"] is None
    assert unload_res["manual_recovery_required"] is True
    assert run_calls == []
    assert legacy_state_file.is_file()
    saved_legacy = json.loads(legacy_state_file.read_text())
    assert saved_legacy["status"] == "manual_recovery_required"
    assert saved_legacy["ram_disk_device"] == "/dev/disk4"

    # 7. Exact matching virtual Disk Image + sentinel token -> DETACHED
    (mount_dir / mr._OWNER_SENTINEL_NAME).write_text(json.dumps({"owner": "modelvault", "owner_token": token}), encoding="utf-8")
    class FakeDone:
        returncode = 0
        stdout = ""
        stderr = ""
    monkeypatch.setattr(mr.subprocess, "run", lambda *a, **kw: (run_calls.append(a), FakeDone())[1])
    ok, reason = mr._detach_ram_disk("/dev/disk4", expected_volume=vol_name, expected_token=token)
    assert ok is True and reason == "detached"
    assert len(run_calls) == 1
    assert run_calls[0][0] == ["hdiutil", "detach", "-force", "/dev/disk4"]


def test_create_ram_disk_rollback_on_format_and_sentinel_failures(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    fake_volumes = tmp_path / "Volumes"
    fake_volumes.mkdir()
    real_path = mr.pathlib.Path
    monkeypatch.setattr(mr.pathlib, "Path", lambda p: fake_volumes if p == "/Volumes" else real_path(p))

    monkeypatch.setattr(mr.subprocess, "check_output", lambda *a, **kw: "/dev/disk42\n")

    class FakeOk:
        returncode = 0
        stdout = ""
        stderr = ""

    # Case 1: format fails AND device is verified unformatted virtual RAM disk -> safely detached
    run_calls = []
    def fake_run_fmt_fail(cmd, *a, **kw):
        run_calls.append(cmd)
        if cmd[0] == "diskutil" and cmd[1] == "erasevolume":
            raise mr.subprocess.CalledProcessError(1, cmd, stderr=b"format boom")
        return FakeOk()

    monkeypatch.setattr(mr.subprocess, "run", fake_run_fmt_fail)
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: {
        "DeviceIdentifier": "disk42",
        "VirtualOrPhysical": "Virtual",
        "BusProtocol": "Disk Image",
        "Internal": False,
        "Ejectable": True,
        "VolumeName": "",
        "MountPoint": "",
    })
    with pytest.raises(mr.subprocess.CalledProcessError):
        mr._create_ram_disk(64, vol_name="MV_RAMDISK_ROLLBACK1", owner_token="t" * 32)
    assert ["hdiutil", "detach", "-force", "/dev/disk42"] in run_calls

    # Case 2: format fails AND ownership check fails (internal disk!) -> NOT detached, manual recovery raised
    run_calls.clear()
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: {
        "DeviceIdentifier": "disk42",
        "VirtualOrPhysical": "Virtual",
        "BusProtocol": "Apple Fabric",
        "Internal": True,
        "Ejectable": False,
        "VolumeName": "",
        "MountPoint": "",
    })
    with pytest.raises(RuntimeError, match="Manual recovery required"):
        mr._create_ram_disk(64, vol_name="MV_RAMDISK_ROLLBACK2", owner_token="t" * 32)
    assert not any(c[0] == "hdiutil" and c[1] == "detach" for c in run_calls)

    # Case 3: format succeeds, sentinel write fails, verified formatted virtual disk -> safely detached
    vol3 = fake_volumes / "MV_RAMDISK_ROLLBACK3"
    vol3.mkdir()
    run_calls.clear()
    monkeypatch.setattr(mr.subprocess, "run", lambda cmd, *a, **kw: (run_calls.append(cmd), FakeOk())[1])
    monkeypatch.setattr(mr, "_get_diskutil_info", lambda target: {
        "DeviceIdentifier": "disk42",
        "VirtualOrPhysical": "Virtual",
        "BusProtocol": "Disk Image",
        "Internal": False,
        "Ejectable": True,
        "VolumeName": "MV_RAMDISK_ROLLBACK3",
        "MountPoint": str(vol3),
    })
    orig_write = real_path.write_text
    def fail_sentinel(self, *a, **kw):
        if self.name == mr._OWNER_SENTINEL_NAME:
            raise OSError("read-only volume")
        return orig_write(self, *a, **kw)
    monkeypatch.setattr(real_path, "write_text", fail_sentinel)
    with pytest.raises(OSError, match="read-only volume"):
        mr._create_ram_disk(64, vol_name="MV_RAMDISK_ROLLBACK3", owner_token="t" * 32)
    assert ["hdiutil", "detach", "-force", "/dev/disk42"] in run_calls

    # Case 4: format succeeds, sentinel write fails, diskutil fails -> NOT detached, manual recovery raised
    run_calls.clear()
    def boom_diskutil(target):
        raise RuntimeError("diskutil crashed")
    monkeypatch.setattr(mr, "_get_diskutil_info", boom_diskutil)
    with pytest.raises(RuntimeError, match="Manual recovery required"):
        mr._create_ram_disk(64, vol_name="MV_RAMDISK_ROLLBACK3", owner_token="t" * 32)
    assert not any(c[0] == "hdiutil" and c[1] == "detach" for c in run_calls)


def test_load_runtime_state_preserves_metadata_when_orphan_detach_fails(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    state_file = tmp_path / "mac_runtime_state.json"
    orig = {
        "pid": 99999999,
        "ram_disk_device": "/dev/disk55",
        "ram_disk_volume": "MV_RAMDISK_ORPHAN1",
        "ram_disk_owner_token": "k" * 32,
        "model_slug": "orphan-model",
    }
    state_file.write_text(json.dumps(orig), encoding="utf-8")
    monkeypatch.setattr(mr.psutil, "pid_exists", lambda _pid: False)
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev, **kw: (False, "Ownership token mismatch; manual recovery required."))

    assert mr.load_runtime_state() is None
    assert state_file.is_file()
    preserved = json.loads(state_file.read_text(encoding="utf-8"))
    assert preserved["status"] == "manual_recovery_required"
    assert preserved["manual_recovery_required"] is True
    assert preserved["ram_disk_device"] == "/dev/disk55"
    assert preserved["ram_disk_volume"] == "MV_RAMDISK_ORPHAN1"
    assert preserved["ram_disk_owner_token"] == "k" * 32
    assert "token mismatch" in preserved["last_recovery_error"].lower()


def test_mac_load_preserves_recovery_state_on_transfer_cancel_when_detach_fails(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setattr(mr.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mr, "find_mac_llama_binary", lambda _="": "/fake/llama-server")
    monkeypatch.setattr(mr, "check_preflight_memory", lambda *a, **kw: (True, 1024, 10**9, "OK"))
    monkeypatch.setattr(mr, "mac_unload_model", lambda: {"unloaded": False, "detached_device": None})
    monkeypatch.setattr(mr, "_create_ram_disk", lambda size_mb: ("/dev/disk91", tmp_path, "MV_RAMDISK_TXFAIL1", "a" * 32))
    monkeypatch.setattr(mr, "load_api_key", lambda: "mv_test_dummy")
    monkeypatch.setattr(mr, "get_mac_memory_snapshot", lambda: {"total_bytes": 16 * 1024**3, "available_bytes": 8 * 1024**3, "used_bytes": 8 * 1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0})
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev, **kw: (False, "resource busy during transfer cancel"))

    def cancel_dl(**kw):
        raise RuntimeError("Transfer cancelled.")

    monkeypatch.setattr(mr, "download_parallel_range", cancel_dl)

    with pytest.raises(RuntimeError, match="Transfer cancelled"):
        mr.mac_load_model(
            ClientConfig(server_url="https://127.0.0.1:8443"),
            model_id="m-tx",
            model_slug="tx-model",
            file_id="f-tx",
            total_size=2048,
            expected_sha256="b" * 64,
        )

    state_file = cfg_dir / "mac_runtime_state.json"
    assert state_file.is_file()
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["status"] == "manual_recovery_required"
    assert saved["manual_recovery_required"] is True
    assert saved["ram_disk_device"] == "/dev/disk91"
    assert saved["ram_disk_volume"] == "MV_RAMDISK_TXFAIL1"
    assert saved["ram_disk_owner_token"] == "a" * 32
    assert "resource busy" in saved["last_recovery_error"]


def test_mac_load_preserves_recovery_state_on_child_startup_failure_when_detach_fails(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setattr(mr.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mr, "find_mac_llama_binary", lambda _="": "/fake/llama-server")
    monkeypatch.setattr(mr, "check_preflight_memory", lambda *a, **kw: (True, 1024, 10**9, "OK"))
    monkeypatch.setattr(mr, "mac_unload_model", lambda: {"unloaded": False, "detached_device": None})
    monkeypatch.setattr(mr, "_create_ram_disk", lambda size_mb: ("/dev/disk92", tmp_path, "MV_RAMDISK_STARTFAIL1", "c" * 32))
    monkeypatch.setattr(mr, "load_api_key", lambda: "mv_test_dummy")
    monkeypatch.setattr(mr, "get_mac_memory_snapshot", lambda: {"total_bytes": 16 * 1024**3, "available_bytes": 8 * 1024**3, "used_bytes": 8 * 1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0})
    monkeypatch.setattr(mr, "download_parallel_range", lambda **kw: {"bytes": 2048, "elapsed_s": 0.1, "mbytes_per_s": 1.0, "sha256": "d" * 64, "sha256_verified": True})
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev, **kw: (False, "detach refused: ownership check error"))

    class DeadProc:
        pid = 123456
        returncode = 1

        def poll(self):
            return 1

    monkeypatch.setattr(mr.subprocess, "Popen", lambda *a, **kw: DeadProc())

    with pytest.raises(RuntimeError, match="exited early"):
        mr.mac_load_model(
            ClientConfig(server_url="https://127.0.0.1:8443"),
            model_id="m-child",
            model_slug="child-model",
            file_id="f-child",
            total_size=2048,
            expected_sha256="d" * 64,
        )

    state_file = cfg_dir / "mac_runtime_state.json"
    assert state_file.is_file()
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["status"] == "manual_recovery_required"
    assert saved["manual_recovery_required"] is True
    assert saved["ram_disk_device"] == "/dev/disk92"
    assert saved["ram_disk_volume"] == "MV_RAMDISK_STARTFAIL1"
    assert saved["ram_disk_owner_token"] == "c" * 32
    assert "ownership check error" in saved["last_recovery_error"]
