"""Model file inspection: SHA-256 hashing, format detection, and real GGUF header parsing."""

from __future__ import annotations

import hashlib
import pathlib
import re
import struct
from typing import Any

# Subset of GGML/GGUF value types for metadata header parsing
_GGUF_TYPE_UINT8 = 0
_GGUF_TYPE_INT8 = 1
_GGUF_TYPE_UINT16 = 2
_GGUF_TYPE_INT16 = 3
_GGUF_TYPE_UINT32 = 4
_GGUF_TYPE_INT32 = 5
_GGUF_TYPE_FLOAT32 = 6
_GGUF_TYPE_BOOL = 7
_GGUF_TYPE_STRING = 8
_GGUF_TYPE_ARRAY = 9
_GGUF_TYPE_UINT64 = 10
_GGUF_TYPE_INT64 = 11
_GGUF_TYPE_FLOAT64 = 12

_QUANT_RE = re.compile(r"(IQ[1-4]_[A-Z]+|Q[2-8]_[A-Z0-9_]+|F16|BF16|F32)", re.IGNORECASE)


def compute_sha256(path: pathlib.Path, chunk_bytes: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_bytes):
            h.update(chunk)
    return h.hexdigest()


def detect_format(relative_path: str) -> str:
    low = relative_path.lower()
    if low.endswith(".gguf"):
        return "gguf"
    if low.endswith(".safetensors") or low.endswith(".safetensors.index.json"):
        return "safetensors"
    if low.endswith(".mlx") or low.endswith(".npz"):
        return "mlx"
    return "other"


def infer_quantization(filename: str) -> str:
    m = _QUANT_RE.search(filename)
    return m.group(1).upper() if m else ""


def _read_exact(fh: Any, n: int) -> bytes:
    data = fh.read(n)
    if len(data) != n:
        raise ValueError("Unexpected EOF while reading GGUF header")
    return data


def _read_gguf_string(fh: Any) -> str:
    (length,) = struct.unpack("<Q", _read_exact(fh, 8))
    if length > 16 * 1024 * 1024:
        raise ValueError("GGUF string length exceeds safety limit")
    return _read_exact(fh, length).decode("utf-8", errors="replace")


def _skip_gguf_value(fh: Any, vtype: int) -> Any:
    if vtype == _GGUF_TYPE_UINT8:
        return struct.unpack("<B", _read_exact(fh, 1))[0]
    if vtype == _GGUF_TYPE_INT8:
        return struct.unpack("<b", _read_exact(fh, 1))[0]
    if vtype == _GGUF_TYPE_UINT16:
        return struct.unpack("<H", _read_exact(fh, 2))[0]
    if vtype == _GGUF_TYPE_INT16:
        return struct.unpack("<h", _read_exact(fh, 2))[0]
    if vtype == _GGUF_TYPE_UINT32:
        return struct.unpack("<I", _read_exact(fh, 4))[0]
    if vtype == _GGUF_TYPE_INT32:
        return struct.unpack("<i", _read_exact(fh, 4))[0]
    if vtype == _GGUF_TYPE_FLOAT32:
        return struct.unpack("<f", _read_exact(fh, 4))[0]
    if vtype == _GGUF_TYPE_BOOL:
        return struct.unpack("<?", _read_exact(fh, 1))[0]
    if vtype == _GGUF_TYPE_STRING:
        return _read_gguf_string(fh)
    if vtype == _GGUF_TYPE_UINT64:
        return struct.unpack("<Q", _read_exact(fh, 8))[0]
    if vtype == _GGUF_TYPE_INT64:
        return struct.unpack("<q", _read_exact(fh, 8))[0]
    if vtype == _GGUF_TYPE_FLOAT64:
        return struct.unpack("<d", _read_exact(fh, 8))[0]
    if vtype == _GGUF_TYPE_ARRAY:
        elem_type, count = struct.unpack("<IQ", _read_exact(fh, 12))
        if count > 2_000_000:
            raise ValueError("GGUF array count exceeds safety limit")
        fixed_sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
        if elem_type in fixed_sizes:
            fh.seek(count * fixed_sizes[elem_type], 1)
            return f"[array:{count}]"
        for _ in range(count):
            _skip_gguf_value(fh, elem_type)
        return f"[array:{count}]"
    raise ValueError(f"Unsupported GGUF value type: {vtype}")


def inspect_gguf_header(path: pathlib.Path, max_kv: int = 128) -> dict[str, Any]:
    """Best-effort GGUF metadata reader (never loads tensor weights into memory)."""
    info: dict[str, Any] = {"valid_gguf": False}
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
            if magic != b"GGUF":
                return info
            version, tensor_count, kv_count = struct.unpack("<IQQ", _read_exact(fh, 20))
            info["valid_gguf"] = True
            info["gguf_version"] = version
            info["tensor_count"] = tensor_count
            info["kv_count"] = kv_count
            kv: dict[str, Any] = {}
            for _ in range(min(kv_count, max_kv)):
                key = _read_gguf_string(fh)
                (vtype,) = struct.unpack("<I", _read_exact(fh, 4))
                val = _skip_gguf_value(fh, vtype)
                if key in {
                    "general.architecture",
                    "general.name",
                    "general.quantization_version",
                    "general.file_type",
                    "general.size_label",
                } or key.endswith((".context_length", ".block_count", ".embedding_length")):
                    kv[key] = val
            arch = str(kv.get("general.architecture", ""))
            info["architecture"] = arch
            info["name"] = str(kv.get("general.name", ""))
            if arch and f"{arch}.context_length" in kv:
                info["context_length"] = int(kv[f"{arch}.context_length"])
            elif any(k.endswith(".context_length") for k in kv):
                ck = next(k for k in kv if k.endswith(".context_length"))
                info["context_length"] = int(kv[ck])
            info["raw_kv"] = kv
    except (OSError, ValueError, struct.error):
        return info
    return info
