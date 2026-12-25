# ADR-0001: Hybrid Inference Architecture (Mode A & Mode B)

- **Status:** Accepted
- **Date:** 2026-12-25

## Context
ModelVault spans two heterogeneous machines:
- **Windows PC**: ~800 GB storage, 16 GB RAM, Intel i5-8400 (CPU-only, Intel UHD 630), Ethernet LAN, not always online.
- **MacBook Air**: Apple M5, 16 GB unified memory, 512 GB SSD (114 GiB currently free), macOS 27.2.1.

Storing all models permanently on the Mac exhausts its limited SSD. Running all inference on the Windows PC wastes the M5 GPU/Neural hardware and produces slow CPU-only token generation.

## Decision
ModelVault will implement **two first-class inference modes** backed by a single central repository on the Windows PC:

1. **Mode A — Mac-local inference**: Model bytes stay authoritatively stored on Windows, are transferred temporarily into Mac RAM over authenticated LAN access, and execute on the Apple M5.
2. **Mode B — Windows PC remote inference**: Model stays on Windows, executes on the Windows CPU, and streams results to the Mac over an authenticated REST API.

Both manual mode selection and automatic recommendation are supported. Automatic selection must never pick a mode that is unavailable, offline, incompatible, or memory-unsafe, and must explain why rejected modes cannot run.

## Alternatives Considered
- **Windows-only inference**: Rejected — leaves M5 Metal/GPU idle and gives poor interactive latency on an i5-8400 CPU.
- **Mac-local synced downloads**: Rejected — violates the central-repository goal and consumes limited Mac SSD space.
- **Single-mode MVP**: Rejected — hybrid support is the core product requirement.

## Consequences
- Higher design complexity: we must maintain compatibility metadata and runtime adapters for both machines.
- Phase 1 must validate both remote-weight loading into Mac RAM and Windows CPU inference early.
- Single authoritative storage simplifies model versioning, hashing, and backup.
