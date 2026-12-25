"""Windows remote CPU inference and hybrid mode recommendation endpoints."""

from __future__ import annotations

from typing import Any

import psutil
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.inference.hybrid import evaluate_modes
from app.schemas.inference import ChatRequest, CompletionRequest, LoadModelRequest, ModeRecommendRequest
from app.security.audit import record_audit_event
from app.security.deps import AuthContext, require_scope

router = APIRouter(prefix="/inference", tags=["inference"])


@router.get("/status")
async def inference_status(
    request: Request,
    _: AuthContext = Depends(require_scope("status:read")),
) -> dict[str, Any]:
    return request.app.state.runtime.get_status()


@router.post("/modes")
async def recommend_mode(
    req: ModeRecommendRequest,
    request: Request,
    _: AuthContext = Depends(require_scope("models:list")),
) -> dict[str, Any]:
    svc = request.app.state.model_service
    runtime = request.app.state.runtime
    settings = request.app.state.settings
    model, version, weight_file, _ = svc.resolve_primary_weights(req.model_id, req.version_id)
    rt_status = runtime.get_status()
    try:
        pc_avail_bytes: int | None = int(psutil.virtual_memory().available)
    except Exception:
        pc_avail_bytes = None
    return {
        "model_id": model["id"],
        "model_slug": model["slug"],
        "version_id": version["id"],
        "format": version["format"],
        "size_bytes": weight_file["size_bytes"],
        **evaluate_modes(
            model_format=version["format"],
            model_size_bytes=weight_file["size_bytes"],
            compatibility=version["compatibility"],
            preference=req.preference,
            context_size=req.context_size,
            mac_available_bytes=req.mac_available_bytes,
            mac_pressure_free_pct=req.mac_pressure_free_pct,
            mac_runtime_available=req.mac_runtime_available,
            pc_online=True,
            pc_available_bytes=pc_avail_bytes,
            pc_runtime_available=bool(rt_status["binary_available"]),
            pc_ram_reserve_bytes=settings.pc_ram_reserve_bytes,
            estimated_bandwidth_mbps=req.estimated_bandwidth_mbps,
        ),
    }


@router.post("/load")
async def load_model(
    req: LoadModelRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("inference:run")),
) -> dict[str, Any]:
    svc = request.app.state.model_service
    runtime = request.app.state.runtime
    model, version, weight_file, path = svc.resolve_primary_weights(req.model_id, req.version_id)
    status = await runtime.load_model(
        model_id=model["id"],
        model_slug=model["slug"],
        version_id=version["id"],
        model_path=path,
        model_format=version["format"],
        model_size_bytes=weight_file["size_bytes"],
        context_size=req.context_size,
        threads=req.threads,
    )
    record_audit_event(
        request.app.state.db,
        event_type="inference.model_loaded",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=model["id"],
        client_ip=auth.client_ip,
        details={"mode": "pc-remote", "slug": model["slug"], "version_tag": version["version_tag"]},
    )
    return status


@router.post("/unload")
async def unload_model(
    request: Request,
    auth: AuthContext = Depends(require_scope("inference:run")),
) -> dict[str, Any]:
    status = await request.app.state.runtime.unload()
    record_audit_event(
        request.app.state.db,
        event_type="inference.model_unloaded",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="runtime",
        resource_id="pc-remote",
        client_ip=auth.client_ip,
    )
    return status


@router.post("/chat")
async def chat_completion(
    req: ChatRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("inference:run")),
):
    runtime = request.app.state.runtime
    payload: dict[str, Any] = {
        "messages": [m.model_dump() for m in req.messages],
        "temperature": req.temperature,
        "top_p": req.top_p,
        "max_tokens": req.max_tokens,
    }
    if req.top_k is not None:
        payload["top_k"] = req.top_k
    if req.seed is not None:
        payload["seed"] = req.seed
    if req.stop:
        payload["stop"] = req.stop

    record_audit_event(
        request.app.state.db,
        event_type="inference.chat",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=req.model_id or "",
        client_ip=auth.client_ip,
        details={"mode": "pc-remote", "stream": req.stream, "message_count": len(req.messages), "max_tokens": req.max_tokens},
    )

    if req.stream:
        return StreamingResponse(
            runtime.chat_stream(payload, requested_model_id=req.model_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-ModelVault-Mode": "pc-remote"},
        )
    return await runtime.chat(payload, requested_model_id=req.model_id)


@router.post("/completions")
async def text_completion(
    req: CompletionRequest,
    request: Request,
    auth: AuthContext = Depends(require_scope("inference:run")),
):
    runtime = request.app.state.runtime
    payload: dict[str, Any] = {
        "prompt": req.prompt,
        "temperature": req.temperature,
        "top_p": req.top_p,
        "max_tokens": req.max_tokens,
    }
    if req.top_k is not None:
        payload["top_k"] = req.top_k
    if req.seed is not None:
        payload["seed"] = req.seed
    if req.stop:
        payload["stop"] = req.stop

    record_audit_event(
        request.app.state.db,
        event_type="inference.completion",
        api_key_id=auth.api_key_id,
        device_id=auth.device_id,
        project_id=auth.project_id,
        resource_type="model",
        resource_id=req.model_id or "",
        client_ip=auth.client_ip,
        details={"mode": "pc-remote", "stream": req.stream, "max_tokens": req.max_tokens},
    )

    if req.stream:
        return StreamingResponse(
            runtime.complete_stream(payload, requested_model_id=req.model_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-ModelVault-Mode": "pc-remote"},
        )
    return await runtime.complete(payload, requested_model_id=req.model_id)
