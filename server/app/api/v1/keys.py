"""API key lifecycle endpoints (create/show-once, list metadata, rotate, revoke)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.schemas.security import ApiKeyCreateRequest, ApiKeyRotateRequest
from app.security.audit import record_audit_event
from app.security.deps import AuthContext, require_scope

router = APIRouter(prefix="/keys", tags=["keys"])


@router.get("")
async def list_keys(
    request: Request,
    _: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    items = request.app.state.auth_service.list_api_keys()
    return {"items": items, "total": len(items)}


@router.post("", status_code=201)
async def create_key(
    req: ApiKeyCreateRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    created = request.app.state.auth_service.create_api_key(
        device_id=req.device_id,
        project_id=req.project_id,
        scopes=req.scopes,
        name=req.name,
        expires_in_days=req.expires_in_days,
    )
    record_audit_event(
        request.app.state.db,
        event_type="key.created",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="api_key",
        resource_id=created["id"],
        client_ip=auth.client_ip,
        details={"prefix": created["prefix"], "scopes": created["scopes"], "target_device": created["device_id"]},
    )
    return created


@router.post("/{key_id}/rotate")
async def rotate_key(
    key_id: str,
    request: Request,
    req: ApiKeyRotateRequest | None = None,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    opts = req or ApiKeyRotateRequest()
    rotated = request.app.state.auth_service.rotate_api_key(
        key_id, expires_in_days=opts.expires_in_days, revoke_previous=opts.revoke_previous
    )
    record_audit_event(
        request.app.state.db,
        event_type="key.rotated",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="api_key",
        resource_id=rotated["id"],
        client_ip=auth.client_ip,
        details={"new_prefix": rotated["prefix"], "rotated_from_id": rotated["rotated_from_id"], "revoke_previous": opts.revoke_previous},
    )
    return rotated


@router.post("/{key_id}/revoke")
async def revoke_key(
    key_id: str,
    request: Request,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    revoked = request.app.state.auth_service.revoke_api_key(key_id)
    record_audit_event(
        request.app.state.db,
        event_type="key.revoked",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="api_key",
        resource_id=revoked["id"],
        client_ip=auth.client_ip,
        details={"prefix": revoked["prefix"]},
    )
    return revoked
