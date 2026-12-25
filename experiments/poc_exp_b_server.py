#!/usr/bin/env python3
"""Minimal isolated Phase 1 PoC server for Experiment B (Mode B CPU) & Experiment A (Range file serve).

Security boundary:
- Intended strictly for Phase 1 LAN feasibility testing over HTTPS (ephemeral PoC cert).
- Generates two ephemeral in-memory test keys at startup (stored ONLY as SHA-256 hashes):
  1) `full_test_key`     scopes: status:read, models:list, models:read, inference:run
  2) `readonly_test_key` scopes: models:list
- Never accepts or stores real production API keys.
- Internal llama-server must bind to 127.0.0.1 only (never exposed on LAN).
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import time
from typing import Any, AsyncIterator

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def file_sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def parse_range(header: str | None, total_size: int) -> tuple[int, int] | None:
    if not header:
        return None
    if not header.startswith("bytes="):
        raise ValueError("Unsupported range unit")
    spec = header[6:].strip()
    if "," in spec:
        raise ValueError("Multi-range unsupported")
    start_s, end_s = spec.split("-", 1)
    if start_s == "" and end_s == "":
        raise ValueError("Empty range")
    if start_s == "":
        length = int(end_s)
        if length <= 0:
            raise ValueError("Invalid suffix length")
        start = max(0, total_size - length)
        end = total_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s != "" else total_size - 1
    if start < 0 or end < start or end >= total_size:
        raise ValueError("Range out of bounds")
    return start, end


def build_app(model_path: pathlib.Path, model_id: str, model_sha256: str, llama_url: str, keys: list[dict[str, Any]]) -> FastAPI:
    app = FastAPI(title="ModelVault Phase 1 PoC Server", version="0.1.0-poc")
    model_size = model_path.stat().st_size

    def authenticate(required_scope: str):
        async def _dep(authorization: str | None = Header(default=None)) -> dict[str, Any]:
            if not authorization or not authorization.startswith("Bearer "):
                raise HTTPException(status_code=401, detail={"error": {"code": "unauthorized", "message": "Missing Bearer token"}})
            token = authorization[7:].strip()
            digest = sha256_hex(token)
            matched = None
            for rec in keys:
                if hmac.compare_digest(digest, rec["hash"]):
                    matched = rec
                    break
            if matched is None:
                raise HTTPException(status_code=401, detail={"error": {"code": "unauthorized", "message": "Invalid or revoked key"}})
            if required_scope not in matched["scopes"]:
                raise HTTPException(status_code=403, detail={"error": {"code": "forbidden", "message": f"Missing required scope: {required_scope}"}})
            return matched

        return _dep

    @app.get("/api/v1/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": "0.1.0-poc", "ts": time.time()}

    @app.get("/api/v1/status")
    async def status(_: dict[str, Any] = Depends(authenticate("status:read"))) -> dict[str, Any]:
        mem: dict[str, Any] = {}
        if psutil is not None:
            vm = psutil.virtual_memory()
            mem = {"total_bytes": vm.total, "available_bytes": vm.available, "used_bytes": vm.used, "percent": vm.percent}
        llama_ok = False
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{llama_url}/health")
                llama_ok = r.status_code == 200
        except httpx.HTTPError:
            llama_ok = False
        return {
            "model_id": model_id,
            "model_size_bytes": model_size,
            "model_sha256": model_sha256,
            "llama_backend_healthy": llama_ok,
            "memory": mem,
        }

    @app.get("/api/v1/models")
    async def list_models(_: dict[str, Any] = Depends(authenticate("models:list"))) -> dict[str, Any]:
        return {
            "models": [
                {
                    "id": model_id,
                    "filename": model_path.name,
                    "format": "gguf",
                    "size_bytes": model_size,
                    "sha256": model_sha256,
                }
            ]
        }

    @app.head("/api/v1/models/{req_model_id}/file")
    @app.get("/api/v1/models/{req_model_id}/file")
    async def get_model_file(
        req_model_id: str,
        request: Request,
        _: dict[str, Any] = Depends(authenticate("models:read")),
    ):
        if req_model_id != model_id:
            raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Unknown model_id"}})
        rng_hdr = request.headers.get("range")
        try:
            rng = parse_range(rng_hdr, model_size)
        except ValueError:
            return JSONResponse(status_code=416, content={"error": {"code": "range_not_satisfiable"}}, headers={"Content-Range": f"bytes */{model_size}"})

        if rng is not None:
            start, end = rng
            length = end - start + 1
            status_code = 206
            headers = {
                "Content-Range": f"bytes {start}-{end}/{model_size}",
            }
        else:
            start, end = 0, model_size - 1
            length = model_size
            status_code = 200
            headers = {}

        headers.update({
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "ETag": f'"{model_sha256}"',
            "X-ModelVault-SHA256": model_sha256,
        })

        if request.method == "HEAD":
            return Response(status_code=status_code, headers=headers)

        def iter_file():
            remaining = length
            with model_path.open("rb") as fh:
                fh.seek(start)
                while remaining > 0:
                    chunk = fh.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        return StreamingResponse(iter_file(), status_code=status_code, media_type="application/octet-stream", headers=headers)

    @app.post("/api/v1/inference/chat")
    async def chat(request: Request, _: dict[str, Any] = Depends(authenticate("inference:run"))):
        body = await request.json()
        req_model = body.get("model", model_id)
        if req_model != model_id:
            raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": f"Model '{req_model}' not available"}})

        stream = bool(body.get("stream", False))
        upstream_payload = {
            "model": model_id,
            "messages": body.get("messages", []),
            "temperature": body.get("temperature", 0.0),
            "max_tokens": body.get("max_tokens", 128),
            "seed": body.get("seed", 42),
            "stream": stream,
        }

        if not stream:
            try:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    r = await client.post(f"{llama_url}/v1/chat/completions", json=upstream_payload)
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=503, detail={"error": {"code": "runtime_unavailable", "message": str(exc)}})
            return JSONResponse(status_code=r.status_code, content=r.json())

        async def sse_proxy() -> AsyncIterator[bytes]:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
                    async with client.stream("POST", f"{llama_url}/v1/chat/completions", json=upstream_payload) as resp:
                        if resp.status_code != 200:
                            err = await resp.aread()
                            yield f"data: {json.dumps({'error': err.decode('utf-8', 'replace')})}\n\n".encode("utf-8")
                            return
                        async for chunk in resp.aiter_bytes():
                            if chunk:
                                yield chunk
            except httpx.HTTPError as exc:
                yield f"data: {json.dumps({'error': {'code': 'runtime_unavailable', 'message': str(exc)}})}\n\n".encode("utf-8")

        return StreamingResponse(sse_proxy(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="192.168.0.108")
    parser.add_argument("--port", type=int, default=18443)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--model-id", default="qwen2.5-0.5b-instruct-q4_k_m")
    parser.add_argument("--llama-url", default="http://127.0.0.1:18081")
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--keys-file", default="", help="Optional path outside git to write ephemeral test keys for automated local inspection")
    args = parser.parse_args()

    model_path = pathlib.Path(args.model_path).resolve()
    if not model_path.is_file():
        raise SystemExit(f"Model file not found: {model_path}")

    print(f"Computing SHA-256 of {model_path} ...", flush=True)
    digest = file_sha256(model_path)
    print(f"Model size={model_path.stat().st_size} sha256={digest}", flush=True)

    full_key = f"mv_poc_full_{secrets.token_urlsafe(18)}"
    ro_key = f"mv_poc_ro_{secrets.token_urlsafe(18)}"
    keys = [
        {"name": "poc_full", "hash": sha256_hex(full_key), "scopes": {"status:read", "models:list", "models:read", "inference:run"}},
        {"name": "poc_ro", "hash": sha256_hex(ro_key), "scopes": {"models:list"}},
    ]

    print(f"EPHEMERAL_FULL_KEY={full_key}", flush=True)
    print(f"EPHEMERAL_RO_KEY={ro_key}", flush=True)
    if args.keys_file:
        pathlib.Path(args.keys_file).write_text(json.dumps({"full_key": full_key, "ro_key": ro_key, "sha256": digest, "size_bytes": model_path.stat().st_size}), encoding="utf-8")

    app = build_app(model_path, args.model_id, digest, args.llama_url, keys)
    uvicorn.run(app, host=args.host, port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key, log_level="info")


if __name__ == "__main__":
    main()
