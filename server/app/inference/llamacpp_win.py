"""Managed Windows CPU llama.cpp (llama-server) adapter with single-model guard & crash recovery."""

from __future__ import annotations

import asyncio
import json
import logging
import pathlib
import shutil
import subprocess
import time
from typing import Any, AsyncIterator

import httpx
import psutil

from app.core.config import Settings
from app.core.errors import ModelVaultError
from app.inference.base import estimate_memory_bytes, format_bytes_human

logger = logging.getLogger(__name__)


def find_llama_server_binary(configured: str) -> str | None:
    if configured:
        p = pathlib.Path(configured)
        if p.is_file():
            return str(p)
        found = shutil.which(configured)
        return found
    for name in ("llama-server", "llama-server.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


class WindowsCpuRuntime:
    """Manages at most one active llama-server CPU subprocess bound strictly to loopback."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._proc: subprocess.Popen[bytes] | None = None
        self._active_model_id: str | None = None
        self._active_model_slug: str | None = None
        self._active_version_id: str | None = None
        self._active_model_path: pathlib.Path | None = None
        self._active_ctx: int | None = None
        self._active_threads: int | None = None
        self._loaded_at: float | None = None
        self._load_duration_s: float | None = None
        self._lock = asyncio.Lock()
        self._sem = asyncio.Semaphore(max(1, settings.max_concurrent_inference))
        self._last_error: str = ""

    @property
    def backend_url(self) -> str:
        return f"http://127.0.0.1:{self.settings.llama_internal_port}"

    def _is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def get_status(self) -> dict[str, Any]:
        alive = self._is_alive()
        if self._proc is not None and not alive:
            self._last_error = f"llama-server exited unexpectedly with code {self._proc.returncode}"
            self._clear_state()

        binary = find_llama_server_binary(self.settings.llama_server_bin)
        rss_bytes = None
        if alive and self._proc is not None:
            try:
                rss_bytes = psutil.Process(self._proc.pid).memory_info().rss
            except psutil.Error:
                rss_bytes = None

        return {
            "runtime": "llama.cpp-cpu",
            "gpu_accelerated": False,
            "binary_path": binary or "",
            "binary_available": bool(binary),
            "state": "ready" if alive else "idle",
            "active_model_id": self._active_model_id if alive else None,
            "active_model_slug": self._active_model_slug if alive else None,
            "active_version_id": self._active_version_id if alive else None,
            "context_size": self._active_ctx if alive else None,
            "threads": self._active_threads if alive else None,
            "process_pid": self._proc.pid if (alive and self._proc) else None,
            "process_rss_bytes": rss_bytes,
            "load_duration_s": self._load_duration_s if alive else None,
            "last_error": self._last_error,
        }

    def _clear_state(self) -> None:
        self._proc = None
        self._active_model_id = None
        self._active_model_slug = None
        self._active_version_id = None
        self._active_model_path = None
        self._active_ctx = None
        self._active_threads = None
        self._loaded_at = None

    async def load_model(
        self,
        *,
        model_id: str,
        model_slug: str,
        version_id: str,
        model_path: pathlib.Path,
        model_format: str,
        model_size_bytes: int,
        context_size: int | None = None,
        threads: int | None = None,
    ) -> dict[str, Any]:
        if model_format != "gguf":
            raise ModelVaultError(
                "incompatible_model",
                f"Windows CPU runtime supports GGUF only; format '{model_format}' is unsupported.",
                status_code=422,
            )

        binary = find_llama_server_binary(self.settings.llama_server_bin)
        if not binary:
            raise ModelVaultError(
                "runtime_unavailable",
                "llama-server binary is not configured or not found on PATH (set MODELVAULT_LLAMA_BIN).",
                status_code=503,
            )

        ctx = context_size or self.settings.llama_context_size
        n_threads = threads or self.settings.llama_threads or max(1, psutil.cpu_count(logical=False) or 4)

        async with self._lock:
            # Reuse if exact model+version+ctx already loaded and healthy.
            if self._is_alive() and self._active_version_id == version_id and self._active_ctx == ctx:
                return self.get_status()

            # Pre-flight RAM check before unloading or spawning.
            avail = psutil.virtual_memory().available
            if self._is_alive() and self._proc is not None:
                try:
                    avail += psutil.Process(self._proc.pid).memory_info().rss
                except psutil.Error:
                    pass
            est = estimate_memory_bytes(
                model_size_bytes=model_size_bytes,
                context_size=ctx,
                buffer_multiplier=1.25,
                safety_margin_bytes=self.settings.pc_ram_reserve_bytes,
            )
            if est.total_estimated_bytes > avail:
                raise ModelVaultError(
                    "insufficient_memory",
                    f"Estimated Windows RAM needed ({format_bytes_human(est.total_estimated_bytes)}) exceeds available RAM ({format_bytes_human(avail)}).",
                    status_code=507,
                    details={"estimated_bytes": est.total_estimated_bytes, "available_bytes": avail},
                )

            await self._stop_locked()

            cmd = [
                binary,
                "-m", str(model_path),
                "--host", "127.0.0.1",
                "--port", str(self.settings.llama_internal_port),
                "--cors-origins", "localhost",
                "-c", str(ctx),
                "-t", str(n_threads),
            ]
            logger.info("Starting Windows CPU llama-server for %s (%s)", model_slug, version_id)
            t0 = time.perf_counter()
            self._last_error = ""
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                self._last_error = str(exc)
                raise ModelVaultError("runtime_unavailable", f"Failed to launch llama-server: {exc}", status_code=503) from exc

            ready = False
            async with httpx.AsyncClient(timeout=2.0) as client:
                while time.perf_counter() - t0 < 90.0:
                    if self._proc.poll() is not None:
                        err = ""
                        if self._proc.stderr:
                            err = self._proc.stderr.read().decode("utf-8", errors="replace")[-1000:]
                        self._last_error = err or f"exited with code {self._proc.returncode}"
                        self._clear_state()
                        raise ModelVaultError("runtime_error", f"llama-server failed to start: {self._last_error}", status_code=500)
                    try:
                        r = await client.get(f"{self.backend_url}/health")
                        if r.status_code == 200:
                            ready = True
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)

            if not ready:
                await self._stop_locked()
                self._last_error = "Timed out waiting for llama-server /health"
                raise ModelVaultError("runtime_timeout", self._last_error, status_code=504)

            self._active_model_id = model_id
            self._active_model_slug = model_slug
            self._active_version_id = version_id
            self._active_model_path = model_path
            self._active_ctx = ctx
            self._active_threads = n_threads
            self._loaded_at = time.time()
            self._load_duration_s = round(time.perf_counter() - t0, 3)
            return self.get_status()

    async def unload(self) -> dict[str, Any]:
        async with self._lock:
            await self._stop_locked()
            return self.get_status()

    async def _stop_locked(self) -> None:
        if self._proc is None:
            return
        proc = self._proc
        if proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.to_thread(proc.wait, 8.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                await asyncio.to_thread(proc.wait, 5.0)
        self._clear_state()

    def _ensure_ready(self, requested_model_id: str | None) -> None:
        if not self._is_alive():
            raise ModelVaultError(
                "model_not_loaded",
                "No model is currently loaded on the Windows PC runtime. Load a model first via /api/v1/inference/load.",
                status_code=409,
            )
        if requested_model_id and requested_model_id not in (self._active_model_id, self._active_model_slug):
            raise ModelVaultError(
                "model_mismatch",
                f"Active Windows model is '{self._active_model_slug}', not '{requested_model_id}'. Unload or load the requested model first.",
                status_code=409,
            )

    async def chat(self, payload: dict[str, Any], *, requested_model_id: str | None = None) -> dict[str, Any]:
        self._ensure_ready(requested_model_id)
        upstream = {**payload, "stream": False}
        async with self._sem:
            try:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    r = await client.post(f"{self.backend_url}/v1/chat/completions", json=upstream)
            except httpx.HTTPError as exc:
                raise ModelVaultError("runtime_unavailable", f"Windows runtime request failed: {exc}", status_code=503) from exc
            if r.status_code != 200:
                raise ModelVaultError("runtime_error", f"Upstream runtime returned {r.status_code}", status_code=502)
            data = r.json()
            data["modelvault"] = {
                "mode": "pc-remote",
                "runtime": "llama.cpp-cpu",
                "model_id": self._active_model_id,
                "model_slug": self._active_model_slug,
            }
            return data

    async def chat_stream(self, payload: dict[str, Any], *, requested_model_id: str | None = None) -> AsyncIterator[bytes]:
        self._ensure_ready(requested_model_id)
        upstream = {**payload, "stream": True}
        async with self._sem:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
                    async with client.stream("POST", f"{self.backend_url}/v1/chat/completions", json=upstream) as r:
                        if r.status_code != 200:
                            err = await r.aread()
                            yield f"data: {json.dumps({'error': {'code': 'runtime_error', 'message': err.decode('utf-8', 'replace')[:500]}})}\n\n".encode("utf-8")
                            return
                        async for chunk in r.aiter_bytes():
                            if chunk:
                                yield chunk
            except httpx.HTTPError as exc:
                yield f"data: {json.dumps({'error': {'code': 'runtime_unavailable', 'message': str(exc)}})}\n\n".encode("utf-8")

    async def complete(self, payload: dict[str, Any], *, requested_model_id: str | None = None) -> dict[str, Any]:
        self._ensure_ready(requested_model_id)
        upstream = {**payload, "stream": False}
        async with self._sem:
            try:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    r = await client.post(f"{self.backend_url}/v1/completions", json=upstream)
            except httpx.HTTPError as exc:
                raise ModelVaultError("runtime_unavailable", f"Windows runtime request failed: {exc}", status_code=503) from exc
            if r.status_code != 200:
                raise ModelVaultError("runtime_error", f"Upstream runtime returned {r.status_code}", status_code=502)
            return r.json()

    async def complete_stream(self, payload: dict[str, Any], *, requested_model_id: str | None = None) -> AsyncIterator[bytes]:
        self._ensure_ready(requested_model_id)
        upstream = {**payload, "stream": True}
        async with self._sem:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
                    async with client.stream("POST", f"{self.backend_url}/v1/completions", json=upstream) as r:
                        if r.status_code != 200:
                            err = await r.aread()
                            yield f"data: {json.dumps({'error': {'code': 'runtime_error', 'message': err.decode('utf-8', 'replace')[:500]}})}\n\n".encode("utf-8")
                            return
                        async for chunk in r.aiter_bytes():
                            if chunk:
                                yield chunk
            except httpx.HTTPError as exc:
                yield f"data: {json.dumps({'error': {'code': 'runtime_unavailable', 'message': str(exc)}})}\n\n".encode("utf-8")
