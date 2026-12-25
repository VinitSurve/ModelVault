"""Device, project, and API key lifecycle management."""

from __future__ import annotations

import datetime
import json
from typing import Any

from app.core.errors import ModelVaultError
from app.core.ids import new_id, utc_now_iso
from app.database.db import Database
from app.security.keys import generate_api_key, hash_api_key, validate_scopes


class AuthService:
    def __init__(self, db: Database, key_pepper: str = "", env: str = "development"):
        self.db = db
        self.key_pepper = key_pepper
        self.env = env

    # --- Devices ---
    def create_device(self, *, name: str, platform: str, arch: str = "", memory_bytes: int | None = None) -> dict[str, Any]:
        did = new_id()
        now = utc_now_iso()
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO devices (id, name, platform, arch, memory_bytes, status, metadata_json, created_at) VALUES (?, ?, ?, ?, ?, 'active', '{}', ?)",
                    (did, name, platform, arch, memory_bytes, now),
                )
        except Exception as exc:
            if "UNIQUE constraint" in str(exc):
                raise ModelVaultError("conflict", f"Device '{name}' already exists.", status_code=409) from exc
            raise
        return self.get_device(did)

    def list_devices(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute("SELECT id, name, platform, arch, memory_bytes, status, last_seen_at, created_at FROM devices ORDER BY created_at DESC;").fetchall()
        return [dict(r) for r in rows]

    def get_device(self, device_id: str) -> dict[str, Any]:
        with self.db.session() as conn:
            row = conn.execute("SELECT id, name, platform, arch, memory_bytes, status, last_seen_at, created_at FROM devices WHERE id = ? OR name = ?;", (device_id, device_id)).fetchone()
        if not row:
            raise ModelVaultError("not_found", f"Device '{device_id}' not found.", status_code=404)
        return dict(row)

    def revoke_device(self, device_id: str) -> dict[str, Any]:
        dev = self.get_device(device_id)
        now = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute("UPDATE devices SET status = 'revoked' WHERE id = ?;", (dev["id"],))
            conn.execute("UPDATE api_keys SET status = 'revoked', revoked_at = ? WHERE device_id = ? AND status = 'active';", (now, dev["id"]))
        return self.get_device(dev["id"])

    # --- Projects ---
    def create_project(self, *, name: str, description: str = "") -> dict[str, Any]:
        pid = new_id()
        now = utc_now_iso()
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO projects (id, name, description, created_at) VALUES (?, ?, ?, ?)",
                    (pid, name, description, now),
                )
        except Exception as exc:
            if "UNIQUE constraint" in str(exc):
                raise ModelVaultError("conflict", f"Project '{name}' already exists.", status_code=409) from exc
            raise
        return self.get_project(pid)

    def list_projects(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute("SELECT id, name, description, created_at FROM projects ORDER BY created_at DESC;").fetchall()
        return [dict(r) for r in rows]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.db.session() as conn:
            row = conn.execute("SELECT id, name, description, created_at FROM projects WHERE id = ? OR name = ?;", (project_id, project_id)).fetchone()
        if not row:
            raise ModelVaultError("not_found", f"Project '{project_id}' not found.", status_code=404)
        return dict(row)

    # --- API Keys ---
    def create_api_key(
        self,
        *,
        device_id: str,
        project_id: str,
        scopes: list[str],
        name: str = "",
        expires_in_days: int | None = None,
        rotated_from_id: str | None = None,
    ) -> dict[str, Any]:
        dev = self.get_device(device_id)
        if dev["status"] != "active":
            raise ModelVaultError("invalid_device", "Cannot issue API key for a revoked device.", status_code=400)
        proj = self.get_project(project_id)
        try:
            clean_scopes = validate_scopes(scopes)
        except ValueError as exc:
            raise ModelVaultError("invalid_scope", str(exc), status_code=400) from exc

        plaintext, prefix = generate_api_key(self.env)
        key_hash = hash_api_key(plaintext, pepper=self.key_pepper)
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        expires_at = None
        if expires_in_days is not None:
            expires_at = (now_dt + datetime.timedelta(days=expires_in_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        kid = new_id()

        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO api_keys (id, name, prefix, key_hash, hash_algorithm, device_id, project_id, scopes_json, status, created_at, expires_at, rotated_from_id)
                VALUES (?, ?, ?, ?, 'hmac-sha256', ?, ?, ?, 'active', ?, ?, ?)
                """,
                (kid, name, prefix, key_hash, dev["id"], proj["id"], json.dumps(clean_scopes), now, expires_at, rotated_from_id),
            )
        return {
            "id": kid,
            "name": name,
            "prefix": prefix,
            "device_id": dev["id"],
            "device_name": dev["name"],
            "project_id": proj["id"],
            "project_name": proj["name"],
            "scopes": clean_scopes,
            "status": "active",
            "created_at": now,
            "expires_at": expires_at,
            "rotated_from_id": rotated_from_id,
            "plaintext_key": plaintext,  # Shown ONCE — never stored or returned again.
        }

    def list_api_keys(self) -> list[dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT k.id, k.name, k.prefix, k.device_id, d.name AS device_name,
                       k.project_id, p.name AS project_name, k.scopes_json, k.status,
                       k.created_at, k.expires_at, k.revoked_at, k.last_used_at, k.rotated_from_id
                FROM api_keys k
                JOIN devices d ON d.id = k.device_id
                JOIN projects p ON p.id = k.project_id
                ORDER BY k.created_at DESC;
                """
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["scopes"] = json.loads(item.pop("scopes_json"))
            out.append(item)
        return out

    def get_api_key_meta(self, key_id: str) -> dict[str, Any]:
        with self.db.session() as conn:
            row = conn.execute(
                """
                SELECT k.id, k.name, k.prefix, k.device_id, d.name AS device_name,
                       k.project_id, p.name AS project_name, k.scopes_json, k.status,
                       k.created_at, k.expires_at, k.revoked_at, k.last_used_at, k.rotated_from_id
                FROM api_keys k
                JOIN devices d ON d.id = k.device_id
                JOIN projects p ON p.id = k.project_id
                WHERE k.id = ? OR k.prefix = ?;
                """,
                (key_id, key_id),
            ).fetchone()
        if not row:
            raise ModelVaultError("not_found", f"API key '{key_id}' not found.", status_code=404)
        out = dict(row)
        out["scopes"] = json.loads(out.pop("scopes_json"))
        return out

    def revoke_api_key(self, key_id: str) -> dict[str, Any]:
        meta = self.get_api_key_meta(key_id)
        if meta["status"] == "revoked":
            return meta
        now = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute("UPDATE api_keys SET status = 'revoked', revoked_at = ? WHERE id = ?;", (now, meta["id"]))
        return self.get_api_key_meta(meta["id"])

    def rotate_api_key(self, key_id: str, *, expires_in_days: int | None = None, revoke_previous: bool = True) -> dict[str, Any]:
        old = self.get_api_key_meta(key_id)
        new_key = self.create_api_key(
            device_id=old["device_id"],
            project_id=old["project_id"],
            scopes=old["scopes"],
            name=old["name"],
            expires_in_days=expires_in_days,
            rotated_from_id=old["id"],
        )
        if revoke_previous:
            self.revoke_api_key(old["id"])
        return new_key
