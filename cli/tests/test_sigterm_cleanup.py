"""Real subprocess-level SIGTERM tests for mac_load_model cancellation & cleanup."""

from __future__ import annotations

import json
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil


def _wait_for(predicate, timeout_s: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_real_sigterm_terminates_child_and_cleans_up(tmp_path: pathlib.Path):
    child_pid_file = tmp_path / "child.pid"
    detach_log = tmp_path / "detach.json"
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()

    # Fake llama-server script that records its PID and waits forever (never runs inference).
    fake_bin = tmp_path / "fake_llama.py"
    fake_bin.write_text(
        f"import os, pathlib, time\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(os.getpid()))\n"
        f"time.sleep(60)\n",
        encoding="utf-8",
    )

    payload = b"ABCD" * 256
    import hashlib
    sha = hashlib.sha256(payload).hexdigest()

    class FastRangeHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            rng = self.headers.get("Range", "bytes=0-")
            s_s, e_s = rng[6:].split("-")
            s = int(s_s)
            e = int(e_s) if e_s else len(payload) - 1
            data = payload[s : e + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {s}-{e}/{len(payload)}")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), FastRangeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    # Wrap fake_bin in a shell shim so Popen executes it cleanly on Linux & macOS.
    shim = tmp_path / "fake_llama_bin"
    shim.write_text(f"#!/bin/sh\nexec {sys.executable} {fake_bin} \"$@\"\n", encoding="utf-8")
    shim.chmod(0o755)

    runner_code = f"""
import json, pathlib, modelvault_cli.mac_runtime as mr
from modelvault_cli.config import ClientConfig

mr.platform.system = lambda: "Darwin"
mr.check_preflight_memory = lambda *a, **kw: (True, 1024, 10**9, "OK")
mr.load_api_key = lambda: "mv_test_dummy"
mr.get_mac_memory_snapshot = lambda: {{"total_bytes": 16*1024**3, "available_bytes": 8*1024**3, "used_bytes": 8*1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0}}
mr._create_ram_disk = lambda size_mb: ("/dev/disk77", pathlib.Path({str(tmp_path)!r}), "MV_RAMDISK_SIGTEST", "s" * 32)
def fake_detach(dev, *, expected_volume="", expected_token=""):
    pathlib.Path({str(detach_log)!r}).write_text(json.dumps({{"dev": dev, "vol": expected_volume, "tok": expected_token}}))
    return True, "detached"
mr._detach_ram_disk = fake_detach

mr.mac_load_model(
    ClientConfig(server_url="http://127.0.0.1:{port}", verify_tls=False, llama_server_bin={str(shim)!r}, mac_local_port=19876, transfer_streams=1),
    model_id="m1",
    model_slug="sigtest",
    file_id="f1",
    total_size={len(payload)},
    expected_sha256={sha!r},
)
"""
    env = {**os.environ, "MODELVAULT_CONFIG_DIR": str(cfg_dir)}
    proc = subprocess.Popen([sys.executable, "-c", runner_code], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert _wait_for(lambda: child_pid_file.is_file() and child_pid_file.read_text().strip().isdigit(), timeout_s=10.0), (
            f"Dummy child never started; proc poll={proc.poll()} stderr={proc.stderr.read() if proc.poll() is not None else 'running'}"
        )
        child_pid = int(child_pid_file.read_text().strip())
        assert psutil.pid_exists(child_pid)

        # Send REAL SIGTERM to the mac_load_model subprocess
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10.0)
        assert proc.returncode != 0

        # Spawned child process MUST be terminated
        assert _wait_for(lambda: not psutil.pid_exists(child_pid), timeout_s=5.0), f"Child PID {child_pid} leaked!"
        # Verified detach MUST have been invoked with matching ownership metadata
        assert detach_log.is_file()
        d = json.loads(detach_log.read_text())
        assert d == {"dev": "/dev/disk77", "vol": "MV_RAMDISK_SIGTEST", "tok": "s" * 32}
        # Runtime state JSON must NOT exist
        assert not (cfg_dir / "mac_runtime_state.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()
        if child_pid_file.is_file():
            try:
                os.kill(int(child_pid_file.read_text().strip()), signal.SIGKILL)
            except Exception:
                pass
        srv.shutdown()
        srv.server_close()


def test_real_sigterm_during_transfer_cancels_and_detaches(tmp_path: pathlib.Path):
    started_file = tmp_path / "dl_started"
    detach_log = tmp_path / "detach_dl.json"
    cfg_dir = tmp_path / "cfg_dl"
    cfg_dir.mkdir()
    total_size = 8 * 1024 * 1024

    class SlowRangeHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            started_file.write_text("yes")
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-{total_size - 1}/{total_size}")
            self.send_header("Content-Length", str(total_size))
            self.end_headers()
            chunk = b"Z" * 16384
            try:
                for _ in range(total_size // len(chunk)):
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), SlowRangeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    runner_code = f"""
import json, pathlib, modelvault_cli.mac_runtime as mr
from modelvault_cli.config import ClientConfig

mr.platform.system = lambda: "Darwin"
mr.find_mac_llama_binary = lambda _="": "/fake/llama-server"
mr.check_preflight_memory = lambda *a, **kw: (True, 1024, 10**9, "OK")
mr.load_api_key = lambda: "mv_test_dummy"
mr.get_mac_memory_snapshot = lambda: {{"total_bytes": 16*1024**3, "available_bytes": 8*1024**3, "used_bytes": 8*1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0}}
mr._create_ram_disk = lambda size_mb: ("/dev/disk66", pathlib.Path({str(tmp_path)!r}), "MV_RAMDISK_DLTEST", "d" * 32)
def fake_detach(dev, *, expected_volume="", expected_token=""):
    pathlib.Path({str(detach_log)!r}).write_text(json.dumps({{"dev": dev, "vol": expected_volume, "tok": expected_token}}))
    return True, "detached"
mr._detach_ram_disk = fake_detach

mr.mac_load_model(
    ClientConfig(server_url="http://127.0.0.1:{port}", verify_tls=False, transfer_streams=1),
    model_id="m1",
    model_slug="dltest",
    file_id="f1",
    total_size={total_size},
    expected_sha256="0" * 64,
)
"""
    env = {**os.environ, "MODELVAULT_CONFIG_DIR": str(cfg_dir)}
    proc = subprocess.Popen([sys.executable, "-c", runner_code], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert _wait_for(started_file.is_file, timeout_s=10.0), "Download never started"
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10.0)
        assert proc.returncode != 0
        assert detach_log.is_file()
        assert json.loads(detach_log.read_text()) == {"dev": "/dev/disk66", "vol": "MV_RAMDISK_DLTEST", "tok": "d" * 32}
        assert not (cfg_dir / "mac_runtime_state.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()
        srv.shutdown()
        srv.server_close()
