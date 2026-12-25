"""Devices management endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.schemas.security import DeviceCreateRequest
from app.security.audit import record_audit_event
from app.security.deps import AuthContext, require_scope

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("")
async def list_devices(
    request: Request,
    _: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    items = request.app.state.auth_service.list_devices()
    return {"items": items, "total": len(items)}


@router.post("", status_code=201)
async def create_device(
    req: DeviceCreateRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    dev = request.app.state.auth_service.create_device(
        name=req.name, platform=req.platform, arch=req.arch, memory_bytes=req.memory_bytes
    )
    record_audit_event(
        request.app.state.db,
        event_type="device.registered",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="device",
        resource_id=dev["id"],
        client_ip=auth.client_ip,
        details={"name": dev["name"], "platform": dev["platform"]},
    )
    return dev


@router.get("/{device_id}")
async def get_device(
    device_id: str,
    request: Request,
    _: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    return request.app.state.auth_service.get_device(device_id)


@router.post("/{device_id}/revoke")
async def revoke_device(
    device_id: str,
    request: Request,
    auth: AuthContext = Depends(require_scope("keys:manage")),
) -> dict[str, Any]:
    dev = request.app.state.auth_service.revoke_device(device_id)
    record_audit_event(
        request.app.state.db,
        event_type="device.revoked",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="device",
        resource_id=dev["id"],
        client_ip=auth.client_ip,
        details={"name": dev["name"]},
    )
    return dev
