"""FastAPI authentication and scope authorization dependencies."""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from typing import Callable

from fastapi import Header, Request

from app.core.errors import ModelVaultError
from app.core.ids import utc_now_iso
from app.security.audit import record_audit_event
from app.security.keys import extract_prefix, verify_api_key


@dataclass
class AuthContext:
    api_key_id: str
    key_prefix: str
    device_id: str
    project_id: str
    scopes: frozenset[str]
    client_ip: str


def _is_expired(expires_at: str | None) -> bool:
    if not expires_at:
        return False
    try:
        dt = datetime.datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return dt <= datetime.datetime.now(datetime.timezone.utc)
    except ValueError:
        return True


def require_scope(scope: str) -> Callable:
    async def _dependency(
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> AuthContext:
        db = request.app.state.db
        settings = request.app.state.settings
        client_ip = request.client.host if request.client else ""

        if not authorization or not authorization.startswith("Bearer "):
            record_audit_event(
                db, event_type="auth.failed", outcome="denied",
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"reason": "missing_bearer"},
            )
            raise ModelVaultError("unauthorized", "Missing or malformed Bearer Authorization header.", status_code=401)

        token = authorization[7:].strip()
        prefix = extract_prefix(token)
        if not prefix:
            record_audit_event(
                db, event_type="auth.failed", outcome="denied",
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"reason": "invalid_format"},
            )
            raise ModelVaultError("unauthorized", "Invalid API key format.", status_code=401)

        with db.session() as conn:
            row = conn.execute(
                """
                SELECT k.id, k.prefix, k.key_hash, k.device_id, k.project_id, k.scopes_json, k.status, k.expires_at,
                       d.status AS device_status
                FROM api_keys k
                JOIN devices d ON d.id = k.device_id
                WHERE k.prefix = ?
                """,
                (prefix,),
            ).fetchone()

        if row is None or not verify_api_key(token, row["key_hash"], pepper=settings.key_pepper):
            record_audit_event(
                db, event_type="auth.failed", outcome="denied",
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"reason": "invalid_key", "prefix": prefix},
            )
            raise ModelVaultError("unauthorized", "Invalid API key.", status_code=401)

        if row["status"] != "active" or row["device_status"] != "active":
            record_audit_event(
                db, event_type="auth.failed", outcome="denied",
                api_key_id=row["id"], device_id=row["device_id"], project_id=row["project_id"],
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"reason": f"key_{row['status']}_device_{row['device_status']}"},
            )
            raise ModelVaultError("unauthorized", "API key or associated device is revoked.", status_code=401)

        if _is_expired(row["expires_at"]):
            with db.transaction() as conn:
                conn.execute("UPDATE api_keys SET status = 'expired' WHERE id = ?;", (row["id"],))
            record_audit_event(
                db, event_type="auth.failed", outcome="denied",
                api_key_id=row["id"], device_id=row["device_id"], project_id=row["project_id"],
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"reason": "expired"},
            )
            raise ModelVaultError("unauthorized", "API key has expired.", status_code=401)

        scopes = frozenset(json.loads(row["scopes_json"]))
        if scope not in scopes:
            record_audit_event(
                db, event_type="auth.forbidden", outcome="denied",
                api_key_id=row["id"], device_id=row["device_id"], project_id=row["project_id"],
                resource_type="endpoint", resource_id=request.url.path,
                client_ip=client_ip, details={"required_scope": scope},
            )
            raise ModelVaultError("forbidden", f"API key lacks required scope '{scope}'.", status_code=403)

        now = utc_now_iso()
        with db.transaction() as conn:
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?;", (now, row["id"]))
            conn.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?;", (now, row["device_id"]))

        return AuthContext(
            api_key_id=row["id"],
            key_prefix=row["prefix"],
            device_id=row["device_id"],
            project_id=row["project_id"],
            scopes=scopes,
            client_ip=client_ip,
        )

    return _dependency
