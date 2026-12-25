"""HTTP Range parsing and memory-efficient chunked file streaming."""

from __future__ import annotations

import pathlib
from typing import Iterator

from app.core.errors import ModelVaultError


def parse_range_header(header: str | None, total_size: int) -> tuple[int, int] | None:
    if not header:
        return None
    val = header.strip()
    if not val.lower().startswith("bytes="):
        raise ModelVaultError("range_not_satisfiable", "Only 'bytes=' Range unit is supported.", status_code=416)
    spec = val[6:].strip()
    if "," in spec or "-" not in spec:
        raise ModelVaultError("range_not_satisfiable", "Multi-range or malformed Range header.", status_code=416)
    start_s, end_s = spec.split("-", 1)
    if not start_s and not end_s:
        raise ModelVaultError("range_not_satisfiable", "Empty byte range.", status_code=416)
    try:
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0 or total_size == 0:
                raise ValueError("Invalid suffix length")
            start = max(0, total_size - suffix)
            end = total_size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else total_size - 1
    except ValueError as exc:
        raise ModelVaultError("range_not_satisfiable", "Malformed byte range integers.", status_code=416) from exc
    if start < 0 or end < start or start >= total_size or end >= total_size:
        raise ModelVaultError("range_not_satisfiable", "Requested byte range out of bounds.", status_code=416)
    return start, end


def iter_file_range(path: pathlib.Path, start: int, end: int, chunk_bytes: int = 2 * 1024 * 1024) -> Iterator[bytes]:
    remaining = end - start + 1
    with path.open("rb") as fh:
        fh.seek(start)
        while remaining > 0:
            data = fh.read(min(chunk_bytes, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data
