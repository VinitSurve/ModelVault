#!/usr/bin/env python3
"""Experiment A — Mac-local M5 inference with remote weights via HTTPS Range into RAM disk.

Measures:
- Transfer elapsed time, throughput (Mbps, MiB/s), and incremental SHA-256 verification.
- RAM disk size & peak memory DURING loading (specifically checking double-buffering).
- System memory pressure, swap delta (sysctl vm.swapusage), and process disk I/O snapshot.
- Actual Metal/GPU execution evidence from llama-server logs (no Neural Engine claims).
- Controlled prompts (temperature=0, seed=42, max_tokens=128) across 3 runs for validity & repeatability.
- Clean teardown of llama-server & RAM disk, verifying zero intentional persistent .gguf files.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import http.client
import json
import os
import pathlib
import re
import ssl
import subprocess
import threading
import time
from typing import Any


CONTROLLED_PROMPTS = [
    ("factual", "In two concise sentences, explain why TCP uses a three-way handshake."),
    ("structured", "List exactly 3 primary colors as a JSON array of lowercase strings. Output JSON only."),
    ("reasoning", "A server has 16 GB RAM and reserves 4 GB for the OS. How many 3 GB models can fit simultaneously? Answer with a brief calculation and final integer."),
]


def parse_swap_used_mb() -> float:
    out = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()
    m = re.search(r"used\s*=\s*([0-9.]+)M", out)
    return float(m.group(1)) if m else -1.0


def parse_memory_free_pct() -> float:
    out = subprocess.check_output(["memory_pressure", "-Q"], text=True)
    m = re.search(r"free percentage:\s*([0-9]+)%", out)
    return float(m.group(1)) if m else -1.0


def parse_vm_stat() -> dict[str, int]:
    out = subprocess.check_output(["vm_stat"], text=True)
    stats: dict[str, int] = {}
    for line in out.splitlines():
        m = re.match(r"^(Pages [^:]+):\s+([0-9]+)\.", line)
        if m:
            stats[m.group(1)] = int(m.group(2))
    return stats


def get_rss_bytes(pid: int) -> int:
    try:
        out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)], text=True).strip()
        return int(out) * 1024 if out else 0
    except subprocess.CalledProcessError:
        return 0


class MemorySampler:
    def __init__(self, target_pid_getter, interval_s: float = 0.25):
        self._getter = target_pid_getter
        self._interval = interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.samples: list[dict[str, Any]] = []
        self.phase = "init"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)

    def _run(self) -> None:
        t0 = time.monotonic()
        while not self._stop.is_set():
            pid = self._getter()
            rss = get_rss_bytes(pid) if pid else 0
            self.samples.append({
                "t": round(time.monotonic() - t0, 3),
                "phase": self.phase,
                "proc_rss_mb": round(rss / (1024 * 1024), 2),
                "swap_used_mb": parse_swap_used_mb(),
                "mem_free_pct": parse_memory_free_pct(),
            })
            self._stop.wait(self._interval)

    def summary_by_phase(self) -> dict[str, Any]:
        phases: dict[str, list[dict[str, Any]]] = {}
        for s in self.samples:
            phases.setdefault(s["phase"], []).append(s)
        out: dict[str, Any] = {}
        for p, rows in phases.items():
            out[p] = {
                "samples": len(rows),
                "peak_proc_rss_mb": max(r["proc_rss_mb"] for r in rows),
                "peak_swap_used_mb": max(r["swap_used_mb"] for r in rows),
                "min_mem_free_pct": min(r["mem_free_pct"] for r in rows),
            }
        return out


def fetch_range_chunk(host: str, port: int, path: str, token: str, cafile: str, start: int, end: int, out_path: pathlib.Path) -> int:
    ctx = ssl.create_default_context(cafile=cafile)
    conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=180.0)
    conn.request("GET", path, headers={"Authorization": f"Bearer {token}", "Range": f"bytes={start}-{end}"})
    resp = conn.getresponse()
    if resp.status != 206:
        raise RuntimeError(f"Expected 206 for range {start}-{end}, got {resp.status}")
    written = 0
    with out_path.open("r+b") as fh:
        fh.seek(start)
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            written += len(chunk)
    conn.close()
    return written


def check_no_gguf_left(dirs: list[pathlib.Path]) -> list[str]:
    found: list[str] = []
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.gguf"):
            found.append(str(p))
    return found


def create_ram_disk(size_mb: int, vol_name: str = "MV_RAMDISK") -> tuple[str, pathlib.Path]:
    sectors = size_mb * 2048  # 512-byte sectors
    dev = subprocess.check_output(["hdiutil", "attach", "-nomount", f"ram://{sectors}"], text=True).strip().split()[0]
    subprocess.run(["diskutil", "erasevolume", "HFS+", vol_name, dev], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return dev, pathlib.Path(f"/Volumes/{vol_name}")


def detach_ram_disk(dev: str) -> None:
    subprocess.run(["hdiutil", "detach", "-force", dev], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-host", default="192.168.0.108")
    parser.add_argument("--server-port", type=int, default=18443)
    parser.add_argument("--model-id", default="qwen2.5-0.5b-instruct-q4_k_m")
    parser.add_argument("--token", required=True)
    parser.add_argument("--cafile", required=True)
    parser.add_argument("--llama-bin", required=True, help="Path to local llama-server binary")
    parser.add_argument("--streams", type=int, default=4)
    parser.add_argument("--ramdisk-mb", type=int, default=700)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    result: dict[str, Any] = {
        "model_id": args.model_id,
        "streams": args.streams,
        "ramdisk_mb": args.ramdisk_mb,
        "baseline": {
            "swap_used_mb": parse_swap_used_mb(),
            "mem_free_pct": parse_memory_free_pct(),
            "vm_stat": parse_vm_stat(),
        },
    }

    ctx = ssl.create_default_context(cafile=args.cafile)
    api_path = f"/api/v1/models/{args.model_id}/file"
    conn = http.client.HTTPSConnection(args.server_host, args.server_port, context=ctx, timeout=15.0)
    conn.request("HEAD", api_path, headers={"Authorization": f"Bearer {args.token}"})
    resp = conn.getresponse()
    resp.read()
    conn.close()
    if resp.status != 200:
        raise SystemExit(f"HEAD failed: {resp.status}")
    model_size = int(resp.getheader("Content-Length") or "0")
    expected_sha = resp.getheader("X-ModelVault-SHA256") or ""
    result["model_size_bytes"] = model_size
    result["expected_sha256"] = expected_sha

    llama_proc: subprocess.Popen[str] | None = None
    ram_dev = ""
    sampler = MemorySampler(lambda: llama_proc.pid if llama_proc else 0, interval_s=0.25)
    sampler.phase = "ramdisk_create"
    sampler.start()

    try:
        ram_dev, mount_dir = create_ram_disk(args.ramdisk_mb)
        result["ramdisk_device"] = ram_dev
        target_path = mount_dir / f"{args.model_id}.gguf"
        # Pre-allocate file strictly on the RAM disk volume.
        with target_path.open("wb") as fh:
            fh.truncate(model_size)

        sampler.phase = "transfer"
        chunk_size = (model_size + args.streams - 1) // args.streams
        ranges = []
        for i in range(args.streams):
            s = i * chunk_size
            e = min(model_size - 1, s + chunk_size - 1)
            if s <= e:
                ranges.append((s, e))

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.streams) as ex:
            futs = [
                ex.submit(fetch_range_chunk, args.server_host, args.server_port, api_path, args.token, args.cafile, s, e, target_path)
                for s, e in ranges
            ]
            bytes_total = sum(f.result() for f in futs)
        transfer_s = time.perf_counter() - t0

        h = hashlib.sha256()
        with target_path.open("rb") as fh:
            while c := fh.read(4 * 1024 * 1024):
                h.update(c)
        actual_sha = h.hexdigest()
        result["transfer"] = {
            "bytes": bytes_total,
            "elapsed_s": round(transfer_s, 3),
            "mbytes_per_s": round((bytes_total / (1024 * 1024)) / transfer_s, 2),
            "mbps": round((bytes_total * 8 / 1_000_000) / transfer_s, 2),
            "sha256_actual": actual_sha,
            "sha256_match": actual_sha == expected_sha,
        }
        if actual_sha != expected_sha:
            raise RuntimeError("SHA-256 mismatch after RAM-disk transfer!")

        # Start local llama-server with Metal GPU offload (-ngl 99) on loopback ONLY.
        sampler.phase = "model_loading"
        log_path = mount_dir / "llama_mac.log"
        log_fh = log_path.open("w", encoding="utf-8")
        t_load0 = time.perf_counter()
        llama_proc = subprocess.Popen(
            [
                args.llama_bin,
                "-m", str(target_path),
                "--host", "127.0.0.1",
                "--port", "18091",
                "-c", "2048",
                "-ngl", "99",
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )

        # Wait until /health returns 200
        ready = False
        while time.perf_counter() - t_load0 < 60.0:
            if llama_proc.poll() is not None:
                break
            try:
                hc = http.client.HTTPConnection("127.0.0.1", 18091, timeout=1.0)
                hc.request("GET", "/health")
                hr = hc.getresponse()
                hr.read()
                hc.close()
                if hr.status == 200:
                    ready = True
                    break
            except OSError:
                pass
            time.sleep(0.15)
        load_s = time.perf_counter() - t_load0
        result["load_time_s"] = round(load_s, 3)
        result["server_ready"] = ready
        if not ready:
            log_fh.close()
            raise RuntimeError(f"llama-server failed to start:\n{log_path.read_text(encoding='utf-8', errors='replace')[-2000:]}")

        # Run controlled prompts (streaming SSE, measure TTFT & tok/s)
        sampler.phase = "inference"
        runs = []
        for run_idx in range(1, 4):
            for label, prompt in CONTROLLED_PROMPTS:
                payload = json.dumps({
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.0,
                    "top_p": 1.0,
                    "seed": 42,
                    "max_tokens": 128,
                    "stream": True,
                }).encode("utf-8")
                ic = http.client.HTTPConnection("127.0.0.1", 18091, timeout=120.0)
                t_req = time.perf_counter()
                ic.request("POST", "/v1/chat/completions", body=payload, headers={"Content-Type": "application/json"})
                ir = ic.getresponse()
                ttft = None
                chunks = []
                timings = None
                buf = b""
                while True:
                    data = ir.read(256)
                    if not data:
                        break
                    buf += data
                    while b"\n\n" in buf:
                        frame, buf = buf.split(b"\n\n", 1)
                        for line in frame.decode("utf-8", "replace").splitlines():
                            if not line.startswith("data: "):
                                continue
                            s = line[6:].strip()
                            if s == "[DONE]":
                                continue
                            try:
                                obj = json.loads(s)
                            except json.JSONDecodeError:
                                continue
                            if "timings" in obj:
                                timings = obj["timings"]
                            choices = obj.get("choices") or []
                            if choices:
                                delta = (choices[0].get("delta") or {}).get("content") or ""
                                if delta:
                                    if ttft is None:
                                        ttft = time.perf_counter() - t_req
                                    chunks.append(delta)
                total_t = time.perf_counter() - t_req
                ic.close()
                runs.append({
                    "run": run_idx,
                    "prompt_label": label,
                    "ttft_s": round(ttft, 4) if ttft is not None else None,
                    "total_s": round(total_t, 4),
                    "timings": timings,
                    "output": "".join(chunks),
                })
        result["inference_runs"] = runs

        log_fh.close()
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        metal_lines = [ln for ln in log_text.splitlines() if any(k in ln.lower() for k in ("metal", "gpu", "offload", "layers", "buffer size", "ggml_metal"))]
        result["metal_log_evidence"] = metal_lines[:40]
        result["version_line"] = subprocess.check_output([args.llama_bin, "--version"], stderr=subprocess.STDOUT, text=True).strip()[:400]

        # Stop server cleanly and detach RAM disk
        sampler.phase = "teardown"
        llama_proc.terminate()
        llama_proc.wait(timeout=10)
        llama_proc = None
        detach_ram_disk(ram_dev)
        ram_dev = ""
        time.sleep(1.0)
    finally:
        if llama_proc is not None:
            llama_proc.terminate()
            try:
                llama_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                llama_proc.kill()
        if ram_dev:
            detach_ram_disk(ram_dev)
        sampler.stop()

    result["memory_by_phase"] = sampler.summary_by_phase()
    post_swap = parse_swap_used_mb()
    result["post_cleanup"] = {
        "swap_used_mb": post_swap,
        "swap_delta_mb": round(post_swap - result["baseline"]["swap_used_mb"], 2),
        "mem_free_pct": parse_memory_free_pct(),
        "vm_stat": parse_vm_stat(),
    }
    home = pathlib.Path.home()
    result["persistent_gguf_check"] = check_no_gguf_left([
        pathlib.Path("."),
        home / ".cache",
        pathlib.Path("/tmp"),
    ])

    print(json.dumps(result, indent=2))
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
