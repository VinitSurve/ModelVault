"""Verify actual modelvault-server serve factory startup path responds to /api/v1/health and exits cleanly."""

from __future__ import annotations

import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import time
import urllib.request


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_modelvault_server_factory_startup_and_shutdown(tmp_path: pathlib.Path):
    port = _free_port()
    env = {
        **os.environ,
        "MODELVAULT_HOST": "127.0.0.1",
        "MODELVAULT_PORT": str(port),
        "MODELVAULT_STORAGE_DIR": str(tmp_path / "models"),
        "MODELVAULT_DB_PATH": str(tmp_path / "data" / "mv.db"),
    }
    cwd = tmp_path / "empty_cwd"
    cwd.mkdir()

    proc = subprocess.Popen(
        [sys.executable, "-m", "app.cli_admin", "serve", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        health = None
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"Server exited early ({proc.returncode}): {proc.stderr.read()}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1.0) as resp:
                    if resp.status == 200:
                        health = json.loads(resp.read().decode("utf-8"))
                        break
            except Exception:
                time.sleep(0.15)
        assert health is not None and health["status"] == "ok", "Server failed to become healthy"
        # Ensure nothing was created in the unrelated CWD
        assert list(cwd.iterdir()) == []
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)
