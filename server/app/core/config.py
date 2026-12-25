"""Environment-driven server configuration (no hardcoded personal paths or IPs)."""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field


def _default_storage_dir() -> pathlib.Path:
    env = os.environ.get("MODELVAULT_STORAGE_DIR")
    if env:
        return pathlib.Path(env)
    return pathlib.Path.cwd() / "model_storage"


def _default_db_path() -> pathlib.Path:
    env = os.environ.get("MODELVAULT_DB_PATH")
    if env:
        return pathlib.Path(env)
    return pathlib.Path.cwd() / "data" / "modelvault.db"


def _default_migrations_dir() -> pathlib.Path:
    env = os.environ.get("MODELVAULT_MIGRATIONS_DIR")
    if env:
        return pathlib.Path(env)
    return pathlib.Path(__file__).resolve().parents[2] / "migrations"


def _parse_cors_origins() -> list[str]:
    raw = os.environ.get("MODELVAULT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return [o.strip() for o in raw.split(",") if o.strip()]


@dataclass
class Settings:
    host: str = field(default_factory=lambda: os.environ.get("MODELVAULT_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("MODELVAULT_PORT", "8443")))
    env: str = field(default_factory=lambda: os.environ.get("MODELVAULT_ENV", "development"))
    storage_dir: pathlib.Path = field(default_factory=_default_storage_dir)
    db_path: pathlib.Path = field(default_factory=_default_db_path)
    migrations_dir: pathlib.Path = field(default_factory=_default_migrations_dir)
    key_pepper: str = field(default_factory=lambda: os.environ.get("MODELVAULT_KEY_PEPPER", ""))
    log_level: str = field(default_factory=lambda: os.environ.get("MODELVAULT_LOG_LEVEL", "INFO"))
    stream_chunk_bytes: int = field(
        default_factory=lambda: int(os.environ.get("MODELVAULT_STREAM_CHUNK_BYTES", str(2 * 1024 * 1024)))
    )
    tls_cert: str = field(default_factory=lambda: os.environ.get("MODELVAULT_TLS_CERT", ""))
    tls_key: str = field(default_factory=lambda: os.environ.get("MODELVAULT_TLS_KEY", ""))
    llama_server_bin: str = field(default_factory=lambda: os.environ.get("MODELVAULT_LLAMA_BIN", ""))
    llama_internal_port: int = field(default_factory=lambda: int(os.environ.get("MODELVAULT_LLAMA_PORT", "18081")))
    llama_threads: int = field(default_factory=lambda: int(os.environ.get("MODELVAULT_LLAMA_THREADS", "0")))
    llama_context_size: int = field(default_factory=lambda: int(os.environ.get("MODELVAULT_LLAMA_CTX", "2048")))
    pc_ram_reserve_bytes: int = field(
        default_factory=lambda: int(os.environ.get("MODELVAULT_PC_RAM_RESERVE_BYTES", str(2 * 1024**3)))
    )
    cors_origins: list[str] = field(default_factory=_parse_cors_origins)
    dashboard_dist: str = field(default_factory=lambda: os.environ.get("MODELVAULT_DASHBOARD_DIST", ""))
    max_concurrent_inference: int = field(default_factory=lambda: int(os.environ.get("MODELVAULT_MAX_CONCURRENT_INFERENCE", "1")))
    allow_insecure_http_warn: bool = True

    def ensure_dirs(self) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
