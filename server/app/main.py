"""ModelVault FastAPI application factory."""

from __future__ import annotations

import logging
import pathlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.v1 import audit, devices, health, inference, keys, models, projects
from app.core.config import Settings
from app.core.errors import ModelVaultError
from app.core.logging import configure_logging
from app.database.db import Database
from app.inference.llamacpp_win import WindowsCpuRuntime
from app.services.auth_service import AuthService
from app.services.model_service import ModelService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    configure_logging(cfg.log_level)
    cfg.ensure_dirs()

    db = Database(cfg.db_path, cfg.migrations_dir)
    db.migrate()

    model_service = ModelService(db, cfg.storage_dir)
    auth_service = AuthService(db, key_pepper=cfg.key_pepper, env=cfg.env)
    runtime = WindowsCpuRuntime(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if cfg.host not in ("127.0.0.1", "localhost") and not (cfg.tls_cert and cfg.tls_key):
            logger.warning(
                "ModelVault bound to %s without TLS! Do not send production API keys over plaintext HTTP.",
                cfg.host,
            )
        yield
        await runtime.unload()

    app = FastAPI(
        title="ModelVault API",
        version=__version__,
        description="Personal centralized AI model repository and hybrid inference management platform.",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.db = db
    app.state.model_service = model_service
    app.state.auth_service = auth_service
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Range"],
        expose_headers=["Content-Range", "Accept-Ranges", "ETag", "X-ModelVault-SHA256", "X-ModelVault-Total-Size", "X-ModelVault-Mode"],
    )

    @app.exception_handler(ModelVaultError)
    async def handle_mv_error(_: Request, exc: ModelVaultError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload())

    prefix = "/api/v1"
    app.include_router(health.router, prefix=prefix)
    app.include_router(models.router, prefix=prefix)
    app.include_router(devices.router, prefix=prefix)
    app.include_router(projects.router, prefix=prefix)
    app.include_router(keys.router, prefix=prefix)
    app.include_router(audit.router, prefix=prefix)
    app.include_router(inference.router, prefix=prefix)

    # Optionally serve built dashboard SPA if MODELVAULT_DASHBOARD_DIST is configured.
    if cfg.dashboard_dist:
        dist = pathlib.Path(cfg.dashboard_dist).resolve()
        if dist.is_dir() and (dist / "index.html").is_file():
            assets_dir = dist / "assets"
            if assets_dir.is_dir():
                app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="dashboard-assets")

            @app.get("/{full_path:path}")
            async def serve_spa(full_path: str):
                if full_path.startswith("api/"):
                    return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "API endpoint not found."}})
                candidate = (dist / full_path).resolve()
                try:
                    candidate.relative_to(dist)
                    if candidate.is_file():
                        return FileResponse(str(candidate))
                except ValueError:
                    pass
                return FileResponse(str(dist / "index.html"))

    return app


app = create_app()
