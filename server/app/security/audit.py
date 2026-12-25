"""Append-only audit event recording (never logs raw secrets or prompt text)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.ids import new_id, utc_now_iso
from app.database.db import Database


def record_audit_event(
    db: Database,
    *,
    event_type: str,
    outcome: str = "success",
    api_key_id: str | None = None,
    device_id: str | None = None,
    project_id: str | None = None,
    resource_type: str = "",
    resource_id: str = "",
    client_ip: str = "",
    details: dict[str, Any] | None = None,
) -> str:
    event_id = new_id()
    safe_details = _strip_sensitive_fields(details or {})
    with db.transaction() as conn:
        _insert_audit(
            conn,
            event_id=event_id,
            event_type=event_type,
            outcome=outcome,
            api_key_id=api_key_id,
            device_id=device_id,
            project_id=project_id,
            resource_type=resource_type,
            resource_id=resource_id,
            client_ip=client_ip,
            details_json=json.dumps(safe_details),
            created_at=utc_now_iso(),
        )
    return event_id


def _insert_audit(conn: sqlite3.Connection, **kwargs: Any) -> None:
    conn.execute(
        """
        INSERT INTO audit_events
        (id, event_type, outcome, api_key_id, device_id, project_id, resource_type, resource_id, client_ip, details_json, created_at)
        VALUES (:event_id, :event_type, :outcome, :api_key_id, :device_id, :project_id, :resource_type, :resource_id, :client_ip, :details_json, :created_at)
        """,
        kwargs,
    )


_SENSITIVE_KEYS = {"authorization", "api_key", "plaintext_key", "token", "secret", "password", "messages", "prompt"}


def _strip_sensitive_fields(details: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in _SENSITIVE_KEYS:
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = _strip_sensitive_fields(v)
        else:
            out[k] = v
    return out
