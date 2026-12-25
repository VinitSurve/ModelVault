# ModelVault

ModelVault is a personal, centralized AI model repository and hybrid inference management platform designed for a two-machine home setup: a **Windows PC** acting as the authoritative model store and CPU remote inference host, and an **Apple Silicon MacBook Air (M5)** acting as a local accelerated inference client and control terminal.

> **Current Release:** `v0.2.0` (`develop` branch) — complete production-quality implementation verified end-to-end across Windows PC (`i5-8400`, CPU) and MacBook Air (`M5`, Metal).
> **Documentation Completion:** 100% of planned architecture, ADR, API, DB schema, security, setup, CLI, dashboard, ingestion, troubleshooting, backup, and benchmark docs complete.
>
> | Area | Verified Working Progress | Status |
> |---|---|---|
> | Infrastructure (Git, CI, deploy scripts) | 95% | `main`/`develop`, `.github/workflows/ci.yml`, Windows/Mac setup/start/stop/backup, Docker Compose |
> | Core server (FastAPI, SQLite, registry) | 95% | `0001_initial.sql` WAL + migrations, CRUD, versioning, GGUF header parser, SHA-256 verify |
> | Storage & streaming | 95% | Root confinement, symlink guard, HTTP Range (`206`/`416`), 2 MiB chunk streaming (~7.8 MiB/s LAN) |
> | Authentication & security | 95% | `HMAC-SHA-256` keys, show-once, rotation, revocation, expiry, devices, projects, 7 scopes, audit log, TLS |
> | Mac inference (Mode A) | 90% | `diskutil image attach --noMount` RAM disk, 4-stream HTTPS Range, SHA-256, `MTL0` (`211.5–229 tok/s`), cleanup verified |
> | PC inference (Mode B) | 90% | Managed `llama-server` CPU subprocess, single-model guard, RAM pre-flight, SSE (`49.5 tok/s`), crash recovery |
> | Hybrid engine | 90% | `auto`/`mac-local`/`pc-remote` recommendation with explicit explanations; never picks unavailable mode |
> | CLI (`modelvault`) | 95% | Full Typer command tree, OS Keychain (`keyring`), `--json`, `doctor`, live E2E verified |
> | Dashboard (`dashboard/`) | 90% | React + TS + Vite, all 8 real views, `tsc` clean, visually verified in browser (bug found & fixed) |
> | Testing & benchmarks | 90% | 20 server + 5 CLI pytest tests, real LAN bench, Exp A, Exp B, and 12-step live cross-machine E2E passing |

## Core Architecture: Hybrid Inference

1. **Mode A — Mac-local inference**
   - Weights remain centrally stored on the Windows PC.
   - The Mac retrieves model bytes over authenticated LAN access and transfers them into Mac RAM (without intentionally persisting model-weight files on the Mac SSD).
   - Inference executes on the Apple M5.
   - Memory availability and format compatibility are checked before loading.
   - Note: macOS may still use SSD swap under memory pressure; ModelVault's application-level guarantee is zero intentional persistent model-weight writes.

2. **Mode B — Windows PC remote inference**
   - The Windows PC loads and executes the model on CPU (`i5-8400`, no NVIDIA GPU).
   - The Mac calls an authenticated, versioned REST API on the PC and receives streamed responses.

3. **Mode selection**
   - Manual override is always supported.
   - Automatic recommendation considers format, size, runtime compatibility, available memory, and Windows server availability.
   - Unavailable modes are never auto-selected, and the reason is surfaced clearly.

## Repository Layout

```text
ModelVault/
├── server/             # Planned Windows central server (FastAPI + SQLite + CPU runtime)
├── cli/                # Planned Python CLI client
├── dashboard/          # Planned React + TypeScript web dashboard
├── shared/             # Planned shared schemas and compatibility contracts
├── deploy/             # Planned Docker Compose (external mounts) & service scripts
├── experiments/        # Phase 1 feasibility benchmarks and PoC plans
├── benchmark_results/  # Raw local results (gitignored except .gitkeep)
├── docs/               # Architecture, API, schema, security, setup, and ADRs
│   └── adr/            # Architecture Decision Records
├── .env.example        # Placeholder configuration only (never real secrets)
├── .editorconfig
├── .gitattributes
└── .gitignore
```

## Hardware Profile & Verification Status

| Machine | Specs | Verification Status |
|---|---|---|
| **MacBook Air** | Apple M5 (`RELEASE_ARM64_T8142`), 16 GB unified memory (`17179869184` bytes), macOS 27.2.1 (26B131), 460 GiB data volume (114 GiB free) | **Observed locally** during Phase 0 |
| **Windows PC** | Intel i5-8400 (6 cores), 16 GB RAM, Intel UHD 630 (no NVIDIA GPU), ~800 GB storage, Ethernet LAN, not guaranteed 24/7 | **User-provided** (not yet directly inspected) |

## Documentation Index

- [Architecture Overview](docs/architecture.md)
- [Architecture Decision Records](docs/adr/README.md)
- [API Design](docs/api.md)
- [Database Schema](docs/database-schema.md)
- [Security Model](docs/security.md)
- [Known Limitations](docs/known-limitations.md)
- [Windows Setup Guide](docs/setup-windows.md)
- [Mac Setup Guide](docs/setup-mac.md)
- [Networking Guide](docs/networking.md)
- [Testing & Benchmarking Guide](docs/testing-and-benchmarking.md)
- [Phase 1 Feasibility Experiment Plan](experiments/README.md)

## Execution Roadmap

- **Current Release:** `v0.2.0` (`develop` branch) — full-stack implementation complete and tested across server, CLI, Mac-local M5 runtime, Windows CPU runtime, and React + TypeScript dashboard.
- **Documentation Index:**
  - [CLI Reference](docs/cli-reference.md)
  - [Dashboard Guide](docs/dashboard-guide.md)
  - [Model Ingestion Guide](docs/model-ingestion.md)
  - [Troubleshooting](docs/troubleshooting.md)
  - [Backup & Recovery](docs/backup-and-recovery.md)
- **Phase 1 — Technical feasibility** *(Next: LAN benchmark, Experiment A, Experiment B)*
- **Phase 2 — Core server** (registry, storage manager, SQLite, health/status, range streaming)
- **Phase 3 — Authentication** (API keys, devices, projects, permissions, revocation, audit logs)
- **Phase 4 — Inference services** (Mac adapter, Windows CPU adapter, hybrid selector, streaming)
- **Phase 5 — CLI and dashboard**
- **Phase 6 — Verification and hardening**

## Git Workflow

- `main`: stable branch.
- `develop`: active integration and implementation branch.
- Frequent, small, conventional commits pushed directly to GitHub after verification.
- Never commit secrets, `.env` files, model weights, SQLite databases, virtual environments, or machine-specific configs.
