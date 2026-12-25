# ADR-0002: Technology Stack Selection

- **Status:** Accepted (validated by Phase 1 experiments, 2026-12-25)
- **Date:** 2026-12-25

## Context
We need a maintainable, lightweight, cross-platform stack suitable for a personal 16 GB Windows PC and an Apple M5 MacBook Air.

## Decision (Candidate Stack)
- **Central Server**: Python + FastAPI + Uvicorn.
- **Metadata Database**: SQLite (WAL mode) with explicit schema migrations.
- **CLI**: Python CLI consuming the versioned REST API (`/api/v1`).
- **Dashboard**: React + TypeScript (built with Vite).
- **Model File Transfer**: Authenticated HTTP streaming with `Range` (`206 Partial Content`) and SHA-256 verification.
- **Inference Runtimes (verified in Phase 1)**:
  - Windows PC (Mode B): `llama.cpp` `1.2.0-dev` (`build 13710`, `win-cpu-x64`) — `46.7–51.2 tok/s` on `Qwen2.5-0.5B Q4_K_M`, `0.997 s` load.
  - MacBook Air (Mode A): `llama.cpp` `1.2.0-dev` (`build 13710`, `macos-arm64`, `MTL0: Apple M5`) — `225.0–229.3 tok/s` on `Qwen2.5-0.5B Q4_K_M`, `7.04 s` load from RAM disk.
  - `MLX` / `MLX-LM`: deferred for optional Mac-only format adapter because GGUF cannot run natively on MLX and MLX cannot run on Windows CPU.
- **Deployment on Windows**: Native Python virtual environment (`uv` + Python `3.12`) at `E:\ModelVault\` to minimize RAM overhead on a 16 GB host running alongside `HomeVault`. Docker Compose kept optional with external bind-mounts.

## Alternatives Considered
- **PostgreSQL**: Unnecessary daemon and RAM overhead for a single-user personal repository.
- **Go / Rust server**: Better raw streaming efficiency and lower footprint, but slower iteration speed with Python ML tooling (`mlx`, `safetensors`, HF metadata). Revisit only if FastAPI streaming fails LAN throughput benchmarks in Phase 1.
- **SMB-only file access**: Harder to enforce per-key API authentication, project scoping, and structured audit logging; also SMB `mmap` can stall or behave poorly on network hiccups. Still worth benchmarking as a comparison point in Phase 1.
- **Docker-only Windows deployment**: Rejected as default because Docker Desktop + WSL2 consumes 1–4 GB of RAM on a 16 GB host that also needs RAM for CPU inference.

## Consequences
- FastAPI + SQLite keeps operational complexity low.
- **Open check for Phase 1**: Verify Python 3.14.7 wheel availability on macOS 27.2.1 (`arm64`) for `mlx`, `mlx-lm`, and `llama-cpp-python`; if unavailable, pin a compatible Python 3.12/3.13 virtualenv via `uv`.
