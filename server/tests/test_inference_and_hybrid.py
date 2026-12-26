"""Tests for hybrid mode selection logic and inference error guards."""

from __future__ import annotations

from app.inference.hybrid import evaluate_modes
from tests.conftest import write_fake_gguf


def _gguf_compat():
    return [
        {"target_mode": "mac-local", "runtime": "llama.cpp-metal", "is_supported": True, "notes": ""},
        {"target_mode": "pc-remote", "runtime": "llama.cpp-cpu", "is_supported": True, "notes": ""},
    ]


def test_hybrid_prefers_mac_when_both_healthy():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=8 * 1024**3,
        mac_pressure_free_pct=50.0,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=10 * 1024**3,
        pc_runtime_available=True,
        estimated_bandwidth_mbps=60.0,
    )
    assert res["recommended_mode"] == "mac-local"
    assert res["modes"]["mac-local"]["available"] is True
    assert res["modes"]["pc-remote"]["available"] is True


def test_hybrid_falls_back_to_pc_when_mac_memory_low():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=4 * 1024**3,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=5 * 1024**3,  # < 4*2.4 GiB
        mac_pressure_free_pct=40.0,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=10 * 1024**3,
        pc_runtime_available=True,
    )
    assert res["recommended_mode"] == "pc-remote"
    assert res["modes"]["mac-local"]["available"] is False
    assert "exceeds Mac available memory" in " ".join(res["modes"]["mac-local"]["unavailable_reasons"])


def test_hybrid_mac_reserve_matches_cli_preflight():
    # Matches live 468.64 MiB Qwen 0.5B case with 3.04 GiB Mac available:
    # required = 491400032*2.4 + 128MiB + 256MiB + 2GiB ≈ 3.47 GiB > 3.04 GiB
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=491_400_032,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=int(3.04 * 1024**3),
        mac_pressure_free_pct=35.0,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=10 * 1024**3,
        pc_runtime_available=True,
    )
    assert res["recommended_mode"] == "pc-remote"
    assert res["modes"]["mac-local"]["available"] is False


def test_hybrid_never_picks_unavailable_manual_mode():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="pc-remote",
        pc_online=False,
        pc_runtime_available=False,
        mac_runtime_available=True,
        mac_available_bytes=8 * 1024**3,
    )
    assert res["recommended_mode"] is None
    assert "offline" in res["explanation"].lower()


def test_hybrid_missing_mac_memory_fails_safe():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=None,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=10 * 1024**3,
        pc_runtime_available=True,
    )
    assert res["modes"]["mac-local"]["available"] is False
    assert "telemetry is unavailable" in " ".join(res["modes"]["mac-local"]["unavailable_reasons"])
    assert res["recommended_mode"] == "pc-remote"


def test_hybrid_missing_pc_memory_fails_safe():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=8 * 1024**3,
        mac_pressure_free_pct=50.0,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=None,
        pc_runtime_available=True,
    )
    assert res["modes"]["pc-remote"]["available"] is False
    assert "telemetry is unavailable" in " ".join(res["modes"]["pc-remote"]["unavailable_reasons"])
    assert res["recommended_mode"] == "mac-local"


def test_hybrid_missing_both_memory_telemetry_recommends_none():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=None,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=None,
        pc_runtime_available=True,
    )
    assert res["recommended_mode"] is None
    assert res["modes"]["mac-local"]["available"] is False
    assert res["modes"]["pc-remote"]["available"] is False


def test_hybrid_zero_memory_telemetry_fails_safe():
    res = evaluate_modes(
        model_format="gguf",
        model_size_bytes=500 * 1024 * 1024,
        compatibility=_gguf_compat(),
        preference="auto",
        mac_available_bytes=0,
        mac_runtime_available=True,
        pc_online=True,
        pc_available_bytes=-1,
        pc_runtime_available=True,
    )
    assert res["recommended_mode"] is None
    assert res["modes"]["mac-local"]["available"] is False
    assert res["modes"]["pc-remote"]["available"] is False


def test_inference_endpoint_handles_psutil_failure(env, monkeypatch):
    import app.api.v1.inference as inf_mod

    def boom():
        raise OSError("telemetry unavailable")

    monkeypatch.setattr(inf_mod.psutil, "virtual_memory", boom)
    write_fake_gguf(env["storage_dir"] / "m" / "tel-q4_k_m.gguf")
    reg = env["client"].post("/api/v1/models", headers=env["admin_hdr"], json={
        "slug": "tel-gguf",
        "display_name": "Telemetry Test GGUF",
        "files": [{"relative_path": "m/tel-q4_k_m.gguf", "role": "weights"}],
    })
    mid = reg.json()["id"]
    modes = env["client"].post("/api/v1/inference/modes", headers=env["inf_hdr"], json={
        "model_id": mid,
        "preference": "auto",
        "mac_available_bytes": None,
        "mac_runtime_available": True,
    })
    assert modes.status_code == 200
    body = modes.json()
    assert body["modes"]["pc-remote"]["available"] is False
    assert body["modes"]["mac-local"]["available"] is False
    assert body["recommended_mode"] is None


def test_inference_endpoint_guards(env):
    c = env["client"]
    # Chat before loading -> 409 model_not_loaded
    r = c.post("/api/v1/inference/chat", headers=env["inf_hdr"], json={
        "messages": [{"role": "user", "content": "Hello"}],
        "stream": False,
    })
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "model_not_loaded"

    # Register model and ask /inference/modes
    write_fake_gguf(env["storage_dir"] / "m" / "small-q4_k_m.gguf")
    reg = c.post("/api/v1/models", headers=env["admin_hdr"], json={
        "slug": "small-gguf",
        "display_name": "Small GGUF",
        "files": [{"relative_path": "m/small-q4_k_m.gguf", "role": "weights"}],
    })
    mid = reg.json()["id"]
    modes = c.post("/api/v1/inference/modes", headers=env["inf_hdr"], json={
        "model_id": mid,
        "preference": "auto",
        "mac_available_bytes": 8 * 1024**3,
        "mac_pressure_free_pct": 55.0,
        "mac_runtime_available": True,
        "estimated_bandwidth_mbps": 50.0,
    })
    assert modes.status_code == 200
    assert modes.json()["recommended_mode"] == "mac-local"
