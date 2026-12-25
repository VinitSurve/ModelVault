"""Shared pytest fixtures for ModelVault server tests."""

from __future__ import annotations

import pathlib
import struct

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.keys import ALL_SCOPES


def write_fake_gguf(path: pathlib.Path, *, arch: str = "qwen2", ctx_len: int = 4096, name: str = "test-model", tail_bytes: bytes = b"WEIGHTS" * 512) -> pathlib.Path:
    """Create a minimal syntactically valid GGUF v3 file with metadata KV pairs for tests."""
    def gguf_str(s: str) -> bytes:
        raw = s.encode("utf-8")
        return struct.pack("<Q", len(raw)) + raw

    kv_items = [
        gguf_str("general.architecture") + struct.pack("<I", 8) + gguf_str(arch),
        gguf_str("general.name") + struct.pack("<I", 8) + gguf_str(name),
        gguf_str(f"{arch}.context_length") + struct.pack("<II", 4, ctx_len),
    ]
    header = b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv_items))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(kv_items) + tail_bytes)
    return path


@pytest.fixture()
def env(tmp_path: pathlib.Path):
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir()
    db_path = tmp_path / "data" / "test.db"
    migrations_dir = pathlib.Path(__file__).resolve().parents[1] / "migrations"
    settings = Settings(
        host="127.0.0.1",
        port=8000,
        storage_dir=storage_dir,
        db_path=db_path,
        migrations_dir=migrations_dir,
        key_pepper="test-pepper-only",
        pc_ram_reserve_bytes=256 * 1024 * 1024,
    )
    app = create_app(settings)
    auth_svc = app.state.auth_service
    dev = auth_svc.create_device(name="test-mac", platform="macos", arch="arm64", memory_bytes=16 * 1024**3)
    proj = auth_svc.create_project(name="test-proj", description="Unit test project")
    admin_key = auth_svc.create_api_key(device_id=dev["id"], project_id=proj["id"], scopes=sorted(ALL_SCOPES), name="admin")
    ro_key = auth_svc.create_api_key(device_id=dev["id"], project_id=proj["id"], scopes=["models:list"], name="ro")
    reader_key = auth_svc.create_api_key(device_id=dev["id"], project_id=proj["id"], scopes=["models:list", "models:read"], name="reader")
    inf_key = auth_svc.create_api_key(device_id=dev["id"], project_id=proj["id"], scopes=["models:list", "inference:run", "status:read"], name="inf")

    with TestClient(app) as client:
        yield {
            "app": app,
            "client": client,
            "storage_dir": storage_dir,
            "tmp_path": tmp_path,
            "device": dev,
            "project": proj,
            "admin_key": admin_key,
            "ro_key": ro_key,
            "reader_key": reader_key,
            "inf_key": inf_key,
            "admin_hdr": {"Authorization": f"Bearer {admin_key['plaintext_key']}"},
            "ro_hdr": {"Authorization": f"Bearer {ro_key['plaintext_key']}"},
            "reader_hdr": {"Authorization": f"Bearer {reader_key['plaintext_key']}"},
            "inf_hdr": {"Authorization": f"Bearer {inf_key['plaintext_key']}"},
        }
