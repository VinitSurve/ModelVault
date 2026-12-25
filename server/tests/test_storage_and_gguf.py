"""Unit tests for storage path confinement, GGUF inspection, and HTTP Range parsing."""

from __future__ import annotations

import pathlib

import pytest

from app.core.errors import ModelVaultError
from app.storage.inspector import detect_format, infer_quantization, inspect_gguf_header
from app.storage.paths import normalize_relative_path, resolve_confined_path
from app.storage.streaming import parse_range_header
from tests.conftest import write_fake_gguf


def test_normalize_valid_relative_paths():
    assert normalize_relative_path("qwen/model-q4_k_m.gguf") == "qwen/model-q4_k_m.gguf"
    assert normalize_relative_path("win\\sub\\model.gguf") == "win/sub/model.gguf"


@pytest.mark.parametrize("bad", ["", "../secret.txt", "a/../../etc/passwd", "/etc/passwd", "C:\\Windows\\win.ini", "a\x00b.gguf"])
def test_normalize_rejects_traversal_and_absolute(bad: str):
    with pytest.raises(ModelVaultError):
        normalize_relative_path(bad)


def test_symlink_escape_rejected(tmp_path: pathlib.Path):
    storage = tmp_path / "storage"
    storage.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = storage / "escape.gguf"
    link.symlink_to(outside)
    with pytest.raises(ModelVaultError) as exc:
        resolve_confined_path(storage, "escape.gguf")
    assert exc.value.status_code == 403


def test_gguf_header_inspector(tmp_path: pathlib.Path):
    p = write_fake_gguf(tmp_path / "qwen2.5-0.5b-q4_k_m.gguf", arch="qwen2", ctx_len=32768, name="QwenTest")
    info = inspect_gguf_header(p)
    assert info["valid_gguf"] is True
    assert info["gguf_version"] == 3
    assert info["architecture"] == "qwen2"
    assert info["context_length"] == 32768
    assert info["name"] == "QwenTest"
    assert infer_quantization(p.name) == "Q4_K_M"
    assert detect_format(p.name) == "gguf"


def test_parse_range_header_valid_and_invalid():
    assert parse_range_header(None, 100) is None
    assert parse_range_header("bytes=0-9", 100) == (0, 9)
    assert parse_range_header("bytes=90-", 100) == (90, 99)
    assert parse_range_header("bytes=-10", 100) == (90, 99)
    for bad in ("items=0-5", "bytes=0-1,2-3", "bytes=100-110", "bytes=10-5", "bytes=-"):
        with pytest.raises(ModelVaultError) as exc:
            parse_range_header(bad, 100)
        assert exc.value.status_code == 416
