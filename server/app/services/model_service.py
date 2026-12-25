"""Model registry business logic (safe registration, versioning, search, integrity verification)."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from app.core.errors import ModelVaultError
from app.core.ids import new_id, utc_now_iso
from app.database.db import Database
from app.schemas.models import (
    ModelDeleteRequest,
    ModelFileInput,
    ModelRegisterRequest,
    ModelUpdateRequest,
    ModelVersionAddRequest,
)
from app.storage.inspector import compute_sha256, detect_format, infer_quantization, inspect_gguf_header
from app.storage.paths import normalize_relative_path, resolve_confined_path


def _default_compatibility(fmt: str, total_size: int) -> list[dict[str, Any]]:
    """Honest format compatibility matrix — never claim unsupported formats work."""
    ram_disk_est = int(total_size * 2.4) + (512 * 1024 * 1024)
    pc_est = int(total_size * 1.25) + (512 * 1024 * 1024)
    if fmt == "gguf":
        return [
            {
                "target_mode": "mac-local",
                "runtime": "llama.cpp-metal",
                "is_supported": 1,
                "min_ram_bytes": ram_disk_est,
                "notes": "GGUF via llama.cpp Metal (RAM-disk baseline ~2.4x size measured in Phase 1).",
            },
            {
                "target_mode": "pc-remote",
                "runtime": "llama.cpp-cpu",
                "is_supported": 1,
                "min_ram_bytes": pc_est,
                "notes": "GGUF via llama.cpp CPU (verified on i5-8400 in Phase 1; no GPU acceleration).",
            },
        ]
    if fmt == "mlx":
        return [
            {
                "target_mode": "mac-local",
                "runtime": "mlx-lm",
                "is_supported": 1,
                "min_ram_bytes": ram_disk_est,
                "notes": "MLX format requires mlx-lm on Apple Silicon (not yet benchmarked in this build).",
            },
            {
                "target_mode": "pc-remote",
                "runtime": "llama.cpp-cpu",
                "is_supported": 0,
                "min_ram_bytes": None,
                "notes": "MLX models are incompatible with Windows CPU inference.",
            },
        ]
    if fmt == "safetensors":
        return [
            {
                "target_mode": "mac-local",
                "runtime": "llama.cpp-metal",
                "is_supported": 0,
                "min_ram_bytes": None,
                "notes": "Safetensors require conversion to GGUF or a compatible MLX adapter before execution.",
            },
            {
                "target_mode": "pc-remote",
                "runtime": "llama.cpp-cpu",
                "is_supported": 0,
                "min_ram_bytes": None,
                "notes": "llama.cpp CPU does not load raw Safetensors directly without conversion.",
            },
        ]
    return [
        {
            "target_mode": "mac-local",
            "runtime": "unknown",
            "is_supported": 0,
            "min_ram_bytes": None,
            "notes": f"Unsupported format '{fmt}'.",
        },
        {
            "target_mode": "pc-remote",
            "runtime": "unknown",
            "is_supported": 0,
            "min_ram_bytes": None,
            "notes": f"Unsupported format '{fmt}'.",
        },
    ]


class ModelService:
    def __init__(self, db: Database, storage_dir: pathlib.Path):
        self.db = db
        self.storage_dir = storage_dir

    def _inspect_files(
        self,
        files_in: list[ModelFileInput],
        fmt_override: str,
        arch_override: str,
        quant_override: str,
        ctx_override: int | None,
    ) -> tuple[list[dict[str, Any]], str, str, str, int | None, int, dict[str, Any]]:
        inspected: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        total_size = 0
        detected_fmt = fmt_override if fmt_override != "auto" else ""
        arch = arch_override
        quant = quant_override
        ctx = ctx_override
        extra_meta: dict[str, Any] = {}

        for item in files_in:
            rel = normalize_relative_path(item.relative_path)
            if rel in seen_paths:
                raise ModelVaultError("duplicate_file", f"Duplicate file path in manifest: {rel}", status_code=400)
            seen_paths.add(rel)
            resolved = resolve_confined_path(self.storage_dir, rel, must_exist=True)
            size = resolved.stat().st_size
            sha = compute_sha256(resolved)
            file_fmt = detect_format(rel)
            if not detected_fmt and item.role == "weights":
                detected_fmt = file_fmt
            if not quant and item.role == "weights":
                quant = infer_quantization(resolved.name)
            if file_fmt == "gguf" and item.role == "weights":
                gguf_info = inspect_gguf_header(resolved)
                if gguf_info.get("valid_gguf"):
                    extra_meta["gguf"] = {k: v for k, v in gguf_info.items() if k != "raw_kv"}
                    if not arch:
                        arch = gguf_info.get("architecture", "")
                    if ctx is None and gguf_info.get("context_length"):
                        ctx = gguf_info["context_length"]
            inspected.append({
                "id": new_id(),
                "relative_path": rel,
                "role": item.role,
                "size_bytes": size,
                "sha256": sha,
                "verified_at": utc_now_iso(),
            })
            total_size += size

        if not detected_fmt:
            detected_fmt = detect_format(inspected[0]["relative_path"])
        return inspected, detected_fmt, arch, quant, ctx, total_size, extra_meta

    def register_model(self, req: ModelRegisterRequest) -> dict[str, Any]:
        inspected, fmt, arch, quant, ctx, total_size, extra_meta = self._inspect_files(
            req.files, req.format, req.architecture, req.quantization, req.context_length
        )
        now = utc_now_iso()
        model_id = new_id()
        version_id = new_id()
        compat = _default_compatibility(fmt, total_size)

        try:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO models (id, slug, display_name, source_provider, source_ref, license, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (model_id, req.slug, req.display_name, req.source_provider, req.source_ref, req.license, req.description, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO model_versions
                    (id, model_id, version_tag, format, quantization, architecture, parameter_count, context_length, total_size_bytes, status, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?)
                    """,
                    (version_id, model_id, req.version_tag, fmt, quant, arch, req.parameter_count, ctx, total_size, json.dumps(extra_meta), now),
                )
                for f in inspected:
                    conn.execute(
                        """
                        INSERT INTO model_files (id, version_id, relative_path, role, size_bytes, sha256, verified_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (f["id"], version_id, f["relative_path"], f["role"], f["size_bytes"], f["sha256"], f["verified_at"]),
                    )
                for c in compat:
                    conn.execute(
                        """
                        INSERT INTO model_compatibility (id, version_id, target_mode, runtime, is_supported, min_ram_bytes, notes)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (new_id(), version_id, c["target_mode"], c["runtime"], c["is_supported"], c["min_ram_bytes"], c["notes"]),
                    )
        except Exception as exc:
            if "UNIQUE constraint" in str(exc):
                raise ModelVaultError("conflict", "A model with that slug or file path is already registered.", status_code=409) from exc
            raise

        return self.get_model(model_id)

    def add_version(self, model_id: str, req: ModelVersionAddRequest) -> dict[str, Any]:
        with self.db.session() as conn:
            exists = conn.execute("SELECT id FROM models WHERE id = ?;", (model_id,)).fetchone()
        if not exists:
            raise ModelVaultError("not_found", f"Model '{model_id}' not found.", status_code=404)

        inspected, fmt, arch, quant, ctx, total_size, extra_meta = self._inspect_files(
            req.files, req.format, req.architecture, req.quantization, req.context_length
        )
        now = utc_now_iso()
        version_id = new_id()
        compat = _default_compatibility(fmt, total_size)

        try:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO model_versions
                    (id, model_id, version_tag, format, quantization, architecture, parameter_count, context_length, total_size_bytes, status, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?)
                    """,
                    (version_id, model_id, req.version_tag, fmt, quant, arch, req.parameter_count, ctx, total_size, json.dumps(extra_meta), now),
                )
                for f in inspected:
                    conn.execute(
                        "INSERT INTO model_files (id, version_id, relative_path, role, size_bytes, sha256, verified_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (f["id"], version_id, f["relative_path"], f["role"], f["size_bytes"], f["sha256"], f["verified_at"]),
                    )
                for c in compat:
                    conn.execute(
                        "INSERT INTO model_compatibility (id, version_id, target_mode, runtime, is_supported, min_ram_bytes, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (new_id(), version_id, c["target_mode"], c["runtime"], c["is_supported"], c["min_ram_bytes"], c["notes"]),
                    )
                conn.execute("UPDATE models SET updated_at = ? WHERE id = ?;", (now, model_id))
        except Exception as exc:
            if "UNIQUE constraint" in str(exc):
                raise ModelVaultError("conflict", "Version tag or file path already exists.", status_code=409) from exc
            raise

        return self.get_model(model_id)

    def list_models(
        self,
        *,
        search: str = "",
        fmt: str = "",
        provider: str = "",
        mode: str = "",
        sort: str = "created_at",
        order: str = "desc",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        sort_col = {
            "created_at": "m.created_at",
            "updated_at": "m.updated_at",
            "display_name": "m.display_name",
            "slug": "m.slug",
        }.get(sort, "m.created_at")
        sort_dir = "ASC" if order.lower() == "asc" else "DESC"

        where = ["1=1"]
        params: list[Any] = []
        if search:
            like = f"%{search}%"
            where.append("(m.slug LIKE ? OR m.display_name LIKE ? OR m.description LIKE ? OR m.source_provider LIKE ?)")
            params.extend([like, like, like, like])
        if provider:
            where.append("m.source_provider = ?")
            params.append(provider)

        sql = f"SELECT m.* FROM models m WHERE {' AND '.join(where)} ORDER BY {sort_col} {sort_dir}"
        with self.db.session() as conn:
            rows = conn.execute(sql, params).fetchall()

        items: list[dict[str, Any]] = []
        for r in rows:
            detail = self._hydrate_model(r)
            if fmt and not any(v["format"] == fmt for v in detail["versions"]):
                continue
            if mode and not any(
                c["target_mode"] == mode and c["is_supported"]
                for v in detail["versions"]
                for c in v["compatibility"]
            ):
                continue
            items.append(detail)

        total = len(items)
        return {"items": items[offset : offset + limit], "total": total, "limit": limit, "offset": offset}

    def get_model(self, model_id_or_slug: str) -> dict[str, Any]:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT * FROM models WHERE id = ? OR slug = ?;", (model_id_or_slug, model_id_or_slug)
            ).fetchone()
        if not row:
            raise ModelVaultError("not_found", f"Model '{model_id_or_slug}' not found.", status_code=404)
        return self._hydrate_model(row)

    def _hydrate_model(self, model_row: Any) -> dict[str, Any]:
        with self.db.session() as conn:
            vrows = conn.execute(
                "SELECT * FROM model_versions WHERE model_id = ? ORDER BY created_at DESC;",
                (model_row["id"],),
            ).fetchall()
            versions = []
            for vr in vrows:
                frows = conn.execute(
                    "SELECT id, version_id, relative_path, role, size_bytes, sha256, verified_at FROM model_files WHERE version_id = ? ORDER BY role, relative_path;",
                    (vr["id"],),
                ).fetchall()
                crows = conn.execute(
                    "SELECT target_mode, runtime, is_supported, min_ram_bytes, notes, tested_at FROM model_compatibility WHERE version_id = ? ORDER BY target_mode, runtime;",
                    (vr["id"],),
                ).fetchall()
                versions.append({
                    "id": vr["id"],
                    "version_tag": vr["version_tag"],
                    "format": vr["format"],
                    "quantization": vr["quantization"],
                    "architecture": vr["architecture"],
                    "parameter_count": vr["parameter_count"],
                    "context_length": vr["context_length"],
                    "total_size_bytes": vr["total_size_bytes"],
                    "status": vr["status"],
                    "metadata": json.loads(vr["metadata_json"] or "{}"),
                    "created_at": vr["created_at"],
                    "files": [dict(f) for f in frows],
                    "compatibility": [
                        {**dict(c), "is_supported": bool(c["is_supported"])} for c in crows
                    ],
                })
        return {
            "id": model_row["id"],
            "slug": model_row["slug"],
            "display_name": model_row["display_name"],
            "source_provider": model_row["source_provider"],
            "source_ref": model_row["source_ref"],
            "license": model_row["license"],
            "description": model_row["description"],
            "created_at": model_row["created_at"],
            "updated_at": model_row["updated_at"],
            "versions": versions,
        }

    def update_model(self, model_id: str, req: ModelUpdateRequest) -> dict[str, Any]:
        model = self.get_model(model_id)
        updates: list[str] = []
        params: list[Any] = []
        for field_name in ("display_name", "source_provider", "source_ref", "license", "description"):
            val = getattr(req, field_name)
            if val is not None:
                updates.append(f"{field_name} = ?")
                params.append(val)
        if updates:
            updates.append("updated_at = ?")
            params.append(utc_now_iso())
            params.append(model["id"])
            with self.db.transaction() as conn:
                conn.execute(f"UPDATE models SET {', '.join(updates)} WHERE id = ?;", params)
        return self.get_model(model["id"])

    def verify_model(self, model_id: str) -> dict[str, Any]:
        model = self.get_model(model_id)
        results = []
        now = utc_now_iso()
        with self.db.transaction() as conn:
            for v in model["versions"]:
                ver_ok = True
                ver_missing = False
                file_checks = []
                for f in v["files"]:
                    try:
                        p = resolve_confined_path(self.storage_dir, f["relative_path"], must_exist=True)
                    except ModelVaultError:
                        ver_ok = False
                        ver_missing = True
                        file_checks.append({"file_id": f["id"], "relative_path": f["relative_path"], "status": "missing"})
                        continue
                    actual_sha = compute_sha256(p)
                    actual_size = p.stat().st_size
                    matched = (actual_sha == f["sha256"]) and (actual_size == f["size_bytes"])
                    if matched:
                        conn.execute("UPDATE model_files SET verified_at = ? WHERE id = ?;", (now, f["id"]))
                        file_checks.append({"file_id": f["id"], "relative_path": f["relative_path"], "status": "ok", "sha256": actual_sha})
                    else:
                        ver_ok = False
                        file_checks.append({
                            "file_id": f["id"],
                            "relative_path": f["relative_path"],
                            "status": "corrupted",
                            "expected_sha256": f["sha256"],
                            "actual_sha256": actual_sha,
                        })
                new_status = "ready" if ver_ok else ("missing" if ver_missing else "corrupted")
                conn.execute("UPDATE model_versions SET status = ? WHERE id = ?;", (new_status, v["id"]))
                results.append({"version_id": v["id"], "version_tag": v["version_tag"], "status": new_status, "files": file_checks})
        return {"model_id": model["id"], "verified_at": now, "versions": results}

    def get_file_record(self, model_id_or_slug: str, file_id: str) -> tuple[dict[str, Any], pathlib.Path]:
        model = self.get_model(model_id_or_slug)
        with self.db.session() as conn:
            row = conn.execute(
                """
                SELECT f.*, v.model_id
                FROM model_files f
                JOIN model_versions v ON v.id = f.version_id
                WHERE f.id = ? AND v.model_id = ?
                """,
                (file_id, model["id"]),
            ).fetchone()
        if not row:
            raise ModelVaultError("not_found", f"File '{file_id}' not found for model '{model_id_or_slug}'.", status_code=404)
        resolved = resolve_confined_path(self.storage_dir, row["relative_path"], must_exist=True)
        return dict(row), resolved

    def delete_model(self, model_id: str, req: ModelDeleteRequest) -> dict[str, Any]:
        model = self.get_model(model_id)
        if req.delete_files and not req.confirm:
            raise ModelVaultError("confirmation_required", "Deleting managed model files requires confirm=true.", status_code=400)
        deleted_files: list[str] = []
        if req.delete_files and req.confirm:
            for v in model["versions"]:
                for f in v["files"]:
                    try:
                        p = resolve_confined_path(self.storage_dir, f["relative_path"], must_exist=True)
                        p.unlink()
                        deleted_files.append(f["relative_path"])
                    except ModelVaultError:
                        continue
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM models WHERE id = ?;", (model["id"],))
        return {"deleted_model_id": model["id"], "slug": model["slug"], "deleted_files": deleted_files}

    def resolve_primary_weights(self, model_id_or_slug: str, version_id: str | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], pathlib.Path]:
        model = self.get_model(model_id_or_slug)
        if not model["versions"]:
            raise ModelVaultError("not_found", "Model has no registered versions.", status_code=404)
        version = None
        if version_id:
            version = next((v for v in model["versions"] if v["id"] == version_id or v["version_tag"] == version_id), None)
            if not version:
                raise ModelVaultError("not_found", f"Version '{version_id}' not found.", status_code=404)
        else:
            version = model["versions"][0]
        weight_file = next((f for f in version["files"] if f["role"] == "weights"), None)
        if not weight_file:
            raise ModelVaultError("not_found", "Model version has no weight file.", status_code=404)
        resolved = resolve_confined_path(self.storage_dir, weight_file["relative_path"], must_exist=True)
        return model, version, weight_file, resolved
