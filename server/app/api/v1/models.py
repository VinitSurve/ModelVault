"""Model registry and authenticated Range file streaming endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse

from app.core.errors import ModelVaultError
from app.schemas.models import (
    ModelDeleteRequest,
    ModelRegisterRequest,
    ModelUpdateRequest,
    ModelVersionAddRequest,
)
from app.security.audit import record_audit_event
from app.security.deps import AuthContext, require_scope
from app.storage.streaming import iter_file_range, parse_range_header

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
async def list_models(
    request: Request,
    search: str = Query(default=""),
    format: str = Query(default=""),
    provider: str = Query(default=""),
    mode: str = Query(default=""),
    sort: str = Query(default="created_at"),
    order: str = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthContext = Depends(require_scope("models:list")),
) -> dict[str, Any]:
    svc = request.app.state.model_service
    return svc.list_models(
        search=search, fmt=format, provider=provider, mode=mode,
        sort=sort, order=order, limit=limit, offset=offset,
    )


@router.get("/{model_id}")
async def get_model(
    model_id: str,
    request: Request,
    _: AuthContext = Depends(require_scope("models:list")),
) -> dict[str, Any]:
    return request.app.state.model_service.get_model(model_id)


@router.post("", status_code=201)
async def register_model(
    req: ModelRegisterRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:manage")),
) -> dict[str, Any]:
    model = request.app.state.model_service.register_model(req)
    record_audit_event(
        request.app.state.db,
        event_type="model.registered",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=model["id"],
        client_ip=auth.client_ip,
        details={"slug": model["slug"], "version_tag": req.version_tag},
    )
    return model


@router.patch("/{model_id}")
async def update_model(
    model_id: str,
    req: ModelUpdateRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:manage")),
) -> dict[str, Any]:
    model = request.app.state.model_service.update_model(model_id, req)
    record_audit_event(
        request.app.state.db,
        event_type="model.updated",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=model["id"],
        client_ip=auth.client_ip,
        details={"slug": model["slug"]},
    )
    return model


@router.post("/{model_id}/versions", status_code=201)
async def add_model_version(
    model_id: str,
    req: ModelVersionAddRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:manage")),
) -> dict[str, Any]:
    model = request.app.state.model_service.add_version(model_id, req)
    record_audit_event(
        request.app.state.db,
        event_type="model.version_added",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=model["id"],
        client_ip=auth.client_ip,
        details={"version_tag": req.version_tag},
    )
    return model


@router.post("/{model_id}/verify")
async def verify_model(
    model_id: str,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:manage")),
) -> dict[str, Any]:
    result = request.app.state.model_service.verify_model(model_id)
    record_audit_event(
        request.app.state.db,
        event_type="model.verified",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=result["model_id"],
        client_ip=auth.client_ip,
        details={"versions": len(result["versions"])},
    )
    return result


@router.delete("/{model_id}")
async def delete_model(
    model_id: str,
    req: ModelDeleteRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:manage")),
) -> dict[str, Any]:
    result = request.app.state.model_service.delete_model(model_id, req)
    record_audit_event(
        request.app.state.db,
        event_type="model.deleted",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=result["deleted_model_id"],
        client_ip=auth.client_ip,
        details={"slug": result["slug"], "deleted_files_count": len(result["deleted_files"])},
    )
    return result


@router.api_route("/{model_id}/files/{file_id}", methods=["GET", "HEAD"])
async def stream_model_file(
    model_id: str,
    file_id: str,
    request: Request,
    auth: AuthContext = Depends(require_scope("models:read")),
):
    file_rec, path = request.app.state.model_service.get_file_record(model_id, file_id)
    total_size = path.stat().st_size
    rng_header = request.headers.get("range")
    try:
        rng = parse_range_header(rng_header, total_size)
    except ModelVaultError:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{total_size}"},
        )

    if rng is not None:
        start, end = rng
        length = end - start + 1
        status_code = 206
        headers = {"Content-Range": f"bytes {start}-{end}/{total_size}"}
    else:
        start, end = 0, max(0, total_size - 1)
        length = total_size
        status_code = 200
        headers = {}

    headers.update({
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "ETag": f'"{file_rec["sha256"]}"',
        "X-ModelVault-SHA256": file_rec["sha256"],
        "X-ModelVault-Total-Size": str(total_size),
    })

    if request.method == "HEAD":
        return Response(status_code=status_code, headers=headers)

    record_audit_event(
        request.app.state.db,
        event_type="model.file_stream",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model_file",
        resource_id=file_id,
        client_ip=auth.client_ip,
        details={"model_id": model_id, "start": start, "end": end, "bytes": length},
    )

    chunk_bytes = request.app.state.settings.stream_chunk_bytes
    return StreamingResponse(
        iter_file_range(path, start, end, chunk_bytes=chunk_bytes),
        status_code=status_code,
        media_type="application/octet-stream",
        headers=headers,
    )
