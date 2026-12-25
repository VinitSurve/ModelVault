"""Strict path confinement inside MODELVAULT_STORAGE_DIR (prevents traversal & symlink escapes)."""

from __future__ import annotations

import pathlib

from app.core.errors import ModelVaultError


def normalize_relative_path(raw: str) -> str:
    if not raw or "\x00" in raw:
        raise ModelVaultError("invalid_path", "Model file path is empty or contains null bytes.", status_code=400)
    normalized = raw.replace("\\", "/").strip()
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ModelVaultError("invalid_path", "Absolute paths are not permitted; use a path relative to storage root.", status_code=400)
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ModelVaultError("invalid_path", "Path traversal ('..') is not permitted.", status_code=400)
    return "/".join(parts)


def resolve_confined_path(storage_root: pathlib.Path, relative_path: str, *, must_exist: bool = True) -> pathlib.Path:
    clean_rel = normalize_relative_path(relative_path)
    root_resolved = storage_root.resolve()
    candidate = (root_resolved / clean_rel)

    # Reject symlinks that resolve outside storage root.
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ModelVaultError(
            "path_escape_denied",
            "Resolved path escapes the configured storage root.",
            status_code=403,
        ) from exc

    if must_exist and not resolved.exists():
        raise ModelVaultError("file_not_found", f"File does not exist in managed storage: {clean_rel}", status_code=404)
    if must_exist and not resolved.is_file():
        raise ModelVaultError("invalid_path", f"Path is not a regular file: {clean_rel}", status_code=400)
    return resolved
