# ModelVault

ModelVault is a personal, centralized AI model repository and hybrid inference management platform designed for a two-machine home setup: a **Windows PC** acting as the authoritative model store and CPU remote inference host, and an **Apple Silicon MacBook Air (M5)** acting as a local accelerated inference client and control terminal.

> **Current Release:** `v0.2.0` (`develop` branch) — complete production-quality implementation verified end-to-end across Windows PC (`i5-8400`, CPU) and MacBook Air (`M5`, Metal).
> **Documentation Completion:** 100% of planned architecture, ADR, API, DB schema, security, setup, CLI, dashboard, ingestion, troubleshooting, backup, and benchmark docs complete.
>
> | Area | Verified Working Progress | Status |
> |---|---|---|
> | Infrastructure (Git, CI, deploy scripts) | 100% | `main`/`develop`, CI green, Windows/Mac scripts, narrow `TCP 8443` Private firewall rule, `pair_handoff.py` |
> | Core server (FastAPI, SQLite, registry) | 100% | `0001_initial.sql` WAL + migrations, CRUD, versioning, GGUF header parser, SHA-256 verify, factory startup |
> | Storage & streaming | 100% | Root confinement, symlink guard, HTTP Range (`206`/`416`), 4-stream transfer (`9.69 MiB/s` measured LAN) |
> | Authentication & security | 98% | `HMAC-SHA-256` + CSPRNG pepper, keyring bootstrap, ACL-hardened Windows files, pinned TLS, 7 scopes, audit log |
> | Mac inference (Mode A) | 98% | Live Keychain + pinned TLS + `2.00 GiB` reserve, `.modelvault_ramdisk_owner`, `MTL0` (`108–126 tok/s` under load; `211–229` idle), clean detach |
> | PC inference (Mode B) | 100% | Managed `llama-server` CPU subprocess, `--cors-origins localhost`, live SSE (`44.2–54.3 tok/s`), restart/offline recovery |
> | Hybrid engine | 100% | `auto`/`mac-local`/`pc-remote`, fail-safe telemetry, 2 GiB reserve aligned with CLI pre-flight, zero silent fallback |
> | CLI (`modelvault`) | 100% | Full Typer command tree, OS Keychain (`--api-key-stdin`), `--json`, `doctor` 6/6 PASS, offline handling verified |
> | Dashboard (`dashboard/`) | 98% | React + TS + Vite, all 8 real views accepted live in Windows Chrome, `banner-ok`/wrapping fixes |
> | Testing & benchmarks | 98% | 33 server + 15 CLI pytest tests (incl. real `SIGTERM` & bootstrap security), E2E, and live production acceptance |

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
| **Windows PC** | Windows 10 Pro (Build 19045), Intel i5-8400 (6C/6T), 16,263 MB RAM (`11,375 MB` free idle), Intel UHD 630 (no NVIDIA GPU), `E:\` (`310.25 GB` free), `100 Mbps` negotiated Ethernet, shares host with `HomeVault` | **Verified** on 2026-12-25 via Chrome Remote Desktop |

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
- [CLI Reference](docs/cli-reference.md)
- [Dashboard Guide](docs/dashboard-guide.md)
- [Model Ingestion Guide](docs/model-ingestion.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Backup & Recovery](docs/backup-and-recovery.md)
- [Phase 1 Feasibility Reports](experiments/README.md)
- [Live 12-Step E2E Results](experiments/e2e-results.md)
- [Production Acceptance & Hardening Report](experiments/production-acceptance-report.md)

## Release Status (`v0.2.0`)

- **Current Branch:** `develop` (`main` kept stable at `b2fec06` until merge review).
- **Verified Delivery:** Full production stack deployed live at `https://192.168.0.108:8443` with narrow `TCP 8443` Private firewall rule, hardened Windows ACLs, CSPRNG pepper, Credential Manager bootstrap, pinned-TLS Mac Keychain pairing, live Mode A (`9.69 MiB/s` transfer, `108–126 tok/s` under load, clean detach), live Mode B (`44.2–54.3 tok/s`), hybrid routing, and all 8 Dashboard sections accepted live in Windows Chrome. See [Production Acceptance Report](experiments/production-acceptance-report.md).
- **Browser Mode A Note:** Browsers cannot create macOS RAM disks or load local model weights directly. To use Mode A from the dashboard's Inference Studio, first start the model on your Mac via `modelvault inference load <slug> --mode mac-local` and configure the loopback bridge URL (`http://127.0.0.1:18091`) in **Settings**.

## Git Workflow

- `main`: stable branch.
- `develop`: active integration and implementation branch.
- Frequent, small, conventional commits pushed directly to GitHub after verification.
- Never commit secrets, `.env` files, model weights, SQLite databases, virtual environments, or machine-specific configs.
