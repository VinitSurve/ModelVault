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
    monkeypatch.setattr(mr, "_create_ram_disk", lambda size_mb: ("/dev/disk99", tmp_path))
    monkeypatch.setattr(mr, "load_api_key", lambda: "mv_test_dummy")
    monkeypatch.setattr(mr, "get_mac_memory_snapshot", lambda: {"total_bytes": 16 * 1024**3, "available_bytes": 8 * 1024**3, "used_bytes": 8 * 1024**3, "percent": 50.0, "swap_used_mb": 0.0, "mem_free_pct": 50.0})

    detached = []
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev: detached.append(dev))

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
    assert detached == ["/dev/disk99"]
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


def test_dead_pid_state_detaches_orphan_ram_disk(tmp_path: pathlib.Path, monkeypatch):
    import modelvault_cli.mac_runtime as mr

    monkeypatch.setenv("MODELVAULT_CONFIG_DIR", str(tmp_path))
    state_file = tmp_path / "mac_runtime_state.json"
    state_file.write_text(json.dumps({"pid": 99999999, "ram_disk_device": "/dev/disk88"}), encoding="utf-8")
    detached = []
    monkeypatch.setattr(mr, "_detach_ram_disk", lambda dev: detached.append(dev))
    monkeypatch.setattr(mr.psutil, "pid_exists", lambda _pid: False)

    assert mr.load_runtime_state() is None
    assert detached == ["/dev/disk88"]
    assert not state_file.exists()
