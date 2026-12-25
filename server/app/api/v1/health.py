"""Health and server status endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app import __version__
from app.core.ids import utc_now_iso
from app.monitoring.telemetry import collect_system_telemetry
from app.security.deps import AuthContext, require_scope

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, Any]:
    """Minimal unauthenticated liveness probe (no sensitive host details)."""
    return {"status": "ok", "version": __version__, "timestamp": utc_now_iso()}


@router.get("/status")
async def status(
    request: Request,
    _: AuthContext = Depends(require_scope("status:read")),
) -> dict[str, Any]:
    settings = request.app.state.settings
    db = request.app.state.db
    runtime = request.app.state.runtime
    telemetry = collect_system_telemetry(settings.storage_dir)
    ok_db, db_msg = db.integrity_check()
    with db.session() as conn:
        counts = {
            "models": conn.execute("SELECT COUNT(*) FROM models;").fetchone()[0],
            "versions": conn.execute("SELECT COUNT(*) FROM model_versions;").fetchone()[0],
            "devices": conn.execute("SELECT COUNT(*) FROM devices WHERE status = 'active';").fetchone()[0],
            "projects": conn.execute("SELECT COUNT(*) FROM projects;").fetchone()[0],
            "active_keys": conn.execute("SELECT COUNT(*) FROM api_keys WHERE status = 'active';").fetchone()[0],
        }
    return {
        "status": "ok",
        "version": __version__,
        "timestamp": utc_now_iso(),
        "tls_enabled": bool(settings.tls_cert and settings.tls_key),
        "database": {"healthy": ok_db, "detail": db_msg},
        "counts": counts,
        "system": telemetry,
        "inference": runtime.get_status(),
    }
