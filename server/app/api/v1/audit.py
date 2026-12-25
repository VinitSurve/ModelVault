"""Audit log query endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.security.deps import AuthContext, require_scope

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit_events(
    request: Request,
    event_type: str = Query(default=""),
    outcome: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: AuthContext = Depends(require_scope("audit:read")),
) -> dict[str, Any]:
    where = ["1=1"]
    params: list[Any] = []
    if event_type:
        where.append("event_type = ?")
        params.append(event_type)
    if outcome:
        where.append("outcome = ?")
        params.append(outcome)

    db = request.app.state.db
    with db.session() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM audit_events WHERE {' AND '.join(where)};", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM audit_events WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ? OFFSET ?;",
            [*params, limit, offset],
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        item["details"] = json.loads(item.pop("details_json") or "{}")
        items.append(item)
    return {"items": items, "total": total, "limit": limit, "offset": offset}
