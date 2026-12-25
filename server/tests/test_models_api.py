"""Integration tests for model registry, versioning, integrity verify, and Range streaming."""

from __future__ import annotations

import hashlib

from tests.conftest import write_fake_gguf


def test_model_lifecycle_and_range_streaming(env):
    client = env["client"]
    storage = env["storage_dir"]
    hdr = env["admin_hdr"]

    # Health is unauthenticated & minimal
    hr = client.get("/api/v1/health")
    assert hr.status_code == 200
    assert hr.json()["status"] == "ok"

    # Place valid fake GGUF in managed storage
    gguf_path = write_fake_gguf(storage / "qwen" / "qwen2.5-0.5b-instruct-q4_k_m.gguf", arch="qwen2", ctx_len=8192)
    raw = gguf_path.read_bytes()
    expected_sha = hashlib.sha256(raw).hexdigest()

    # Register model
    reg = client.post("/api/v1/models", headers=hdr, json={
        "slug": "qwen2.5-0.5b",
        "display_name": "Qwen 2.5 0.5B Instruct",
        "version_tag": "q4_k_m",
        "source_provider": "qwen",
        "source_ref": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "license": "apache-2.0",
        "description": "Small hybrid test model",
        "files": [{"relative_path": "qwen/qwen2.5-0.5b-instruct-q4_k_m.gguf", "role": "weights"}],
    })
    assert reg.status_code == 201, reg.text
    model = reg.json()
    mid = model["id"]
    ver = model["versions"][0]
    assert ver["format"] == "gguf"
    assert ver["architecture"] == "qwen2"
    assert ver["quantization"] == "Q4_K_M"
    assert ver["context_length"] == 8192
    assert ver["files"][0]["sha256"] == expected_sha
    assert {c["target_mode"] for c in ver["compatibility"] if c["is_supported"]} == {"mac-local", "pc-remote"}
    fid = ver["files"][0]["id"]

    # List/search/filter
    lst = client.get("/api/v1/models?search=Qwen&format=gguf&mode=mac-local", headers=env["ro_hdr"])
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    # HEAD & Range streaming
    head = client.head(f"/api/v1/models/{mid}/files/{fid}", headers=env["reader_hdr"])
    assert head.status_code == 200
    assert head.headers["x-modelvault-sha256"] == expected_sha
    assert int(head.headers["content-length"]) == len(raw)

    r_part = client.get(f"/api/v1/models/{mid}/files/{fid}", headers={**env["reader_hdr"], "Range": "bytes=10-109"})
    assert r_part.status_code == 206
    assert r_part.headers["content-range"] == f"bytes 10-109/{len(raw)}"
    assert r_part.content == raw[10:110]

    r_bad = client.get(f"/api/v1/models/{mid}/files/{fid}", headers={**env["reader_hdr"], "Range": f"bytes={len(raw)}-{len(raw)+10}"})
    assert r_bad.status_code == 416

    # Update metadata
    upd = client.patch(f"/api/v1/models/{mid}", headers=hdr, json={"description": "Updated desc"})
    assert upd.status_code == 200
    assert upd.json()["description"] == "Updated desc"

    # Add second version (MLX -> Mac-local only!)
    mlx_file = storage / "qwen" / "weights.npz"
    mlx_file.write_bytes(b"MLX_STUB")
    v2 = client.post(f"/api/v1/models/{mid}/versions", headers=hdr, json={
        "version_tag": "mlx-stub",
        "files": [{"relative_path": "qwen/weights.npz", "role": "weights"}],
    })
    assert v2.status_code == 201
    mlx_ver = next(v for v in v2.json()["versions"] if v["version_tag"] == "mlx-stub")
    pc_compat = next(c for c in mlx_ver["compatibility"] if c["target_mode"] == "pc-remote")
    assert pc_compat["is_supported"] is False

    # Verify OK
    v_ok = client.post(f"/api/v1/models/{mid}/verify", headers=hdr)
    assert v_ok.status_code == 200
    assert all(v["status"] == "ready" for v in v_ok.json()["versions"])

    # Tamper detection -> corrupted
    gguf_path.write_bytes(raw + b"TAMPER")
    v_bad = client.post(f"/api/v1/models/{mid}/verify", headers=hdr)
    assert v_bad.status_code == 200
    q_ver = next(v for v in v_bad.json()["versions"] if v["version_tag"] == "q4_k_m")
    assert q_ver["status"] == "corrupted"

    # Delete files requires confirm=true
    d_refused = client.request("DELETE", f"/api/v1/models/{mid}", headers=hdr, json={"delete_files": True, "confirm": False})
    assert d_refused.status_code == 400
    assert gguf_path.exists()

    d_ok = client.request("DELETE", f"/api/v1/models/{mid}", headers=hdr, json={"delete_files": True, "confirm": True})
    assert d_ok.status_code == 200
    assert not gguf_path.exists()
    assert not mlx_file.exists()


def test_register_rejects_path_traversal(env):
    r = env["client"].post("/api/v1/models", headers=env["admin_hdr"], json={
        "slug": "bad-model",
        "display_name": "Bad",
        "files": [{"relative_path": "../../etc/passwd", "role": "weights"}],
    })
    assert r.status_code == 400
