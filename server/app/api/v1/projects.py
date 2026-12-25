"""Projects management endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.schemas.security import ProjectCreateRequest
from app.security.audit import record_audit_event
from app.security.deps import AuthContext, require_scope

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("")
async def list_projects(
    request: Request,
    _: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    items = request.app.state.auth_service.list_projects()
    return {"items": items, "total": len(items)}


@router.post("", status_code=201)
async def create_project(
    req: ProjectCreateRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    proj = request.app.state.auth_service.create_project(name=req.name, description=req.description)
    record_audit_event(
        request.app.state.db,
        event_type="project.created",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="project",
        resource_id=proj["id"],
        client_ip=auth.client_ip,
        details={"name": proj["name"]},
    )
    return proj
