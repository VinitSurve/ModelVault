# Architecture Overview

## 1. System Context

ModelVault separates **authoritative model storage** from **where inference computes**.

```mermaid
flowchart LR
    subgraph Win["Windows PC (Central Server, Ethernet LAN)"]
        Repo[("Managed Storage\n(Model Weights)")]
        DB[("SQLite\n(Metadata, Keys, Audit)")]
        API["FastAPI Control &\nData Plane (/api/v1)"]
        WinRT["CPU Inference Runtime\n(Mode B)"]
        API --> DB
        API --> Repo
        API --> WinRT
        WinRT --> Repo
    end

    subgraph Mac["MacBook Air M5 (Client & Local Compute)"]
        CLI["Python CLI"]
        UI["React + TS Dashboard"]
        Selector["Hybrid Mode Selector"]
        MacRT["Mac M5 Inference Runtime\n(Mode A, RAM-backed)"]
        RAM[("Unified Memory\n(16 GB)")]
        CLI --> Selector
        UI --> Selector
        Selector --> MacRT
        MacRT --> RAM
    end

    Mac -- "Authenticated HTTPS/HTTP (LAN)\nAPI + HTTP Range streaming" --> API
    Mac -- "Authenticated Inference Request\n(SSE streaming response)" --> API
```

## 2. Observed Facts vs. User-Provided Specs vs. Assumptions

To keep engineering decisions honest, this document distinguishes three categories:

### Observed Locally (MacBook Air, Phase 0)
- CPU / SoC: Apple M5 (`RELEASE_ARM64_T8142`, `arm64`)
- Memory: 16 GB unified memory (`17179869184` bytes)
- OS: macOS 27.2.1 (Build `26B131`)
- Disk: `/System/Volumes/Data` 460 GiB total, 320 GiB used, 114 GiB available (74% used)
- Installed runtimes/tools: Python 3.14.7, Node v24.21.0, Git 2.54.0, Homebrew 7.0.21, `uv` 0.13.7, Docker 29.9.2, `pytest` 9.2.0, `fastapi`, `pydantic`
- Not currently installed: `mlx`, `mlx_lm`, `llama_cpp`, `llama-cli`, `llama-server`, `ollama`, `safetensors`, `uvicorn`, `httpx`, `ruff`, `iperf3`

### Verified on Windows PC (2026-12-25 via Chrome Remote Desktop)
- OS: Microsoft Windows 10 Pro (`10.0.19045`, Build `19045`), `H110M-H`
- CPU: Intel Core `i5-8400` @ `2.80 GHz` (`6` cores, `6` threads)
- RAM: `16,263 MB` total, `11,375 MB` available at idle (co-located with `homevault.service`, kept strictly separate)
- GPU: Intel UHD Graphics 630 (no NVIDIA GPU; CPU-only inference)
- Storage: `C:\` (`122.39 GB` free), `D:\` (`93.80 GB` free), **`E:\` (`310.25 GB` free — ModelVault storage root)**
- Connectivity: `Realtek PCIe GbE` (`192.168.0.108/24`, `Private` profile), negotiated **`100 Mbps`** link speed
- Remote administration: Chrome Remote Desktop (admin tool only; does not replace ModelVault networking/auth)

### Measured Phase 1 & `v0.2.0` Outcomes (Superseding Earlier Assumptions)
- **LAN throughput (TLS):** Raw RAM-to-RAM measured `5.78 MiB/s` (1-stream) / `8.01 MiB/s` (4-stream); production `v0.2.0` `2 MiB` chunked Range streaming reached `~7.7 MiB/s` end-to-end (`~61.1 s` incl. RAM-disk setup and SHA-256 verification for `468.64 MiB`).
- **Python runtime compatibility:** Older `mlx` releases lacked `cp314` wheels; production server and CLI use isolated **Python `3.12`** virtualenvs managed via `uv`.
- **Mode A RAM-disk loading:** Verified using modern `diskutil image attach --noMount` on macOS 27.2.1 with zero intentional `.gguf` writes; measured `~2.4×` memory footprint (`468.64 MiB` file + `659.95 MiB` RSS) on `Qwen2.5-0.5B`.
- **Measured inference speed (`Qwen2.5-0.5B-Instruct Q4_K_M`, `llama.cpp b13710`):** Windows `i5-8400` CPU `46.7–51.2 tok/s` (`0.81–1.00 s` load); Mac M5 `MTL0` `211.5–229.3 tok/s` (`0.43 s` warm load, `7.04 s` cold Metal init).
- **Fail-safe mode selection:** Automatic mode refuses to mark a mode safe/available when critical memory telemetry (`mac_available_bytes` / `pc_available_bytes`) is missing or non-positive.

## 3. Core Architectural Components

### 3.1 Windows Central Server (`server/`)
- **Control plane**: Versioned REST API (`/api/v1`) for health, device status, model registry metadata, compatibility info, API keys, devices, projects, and audit logs.
- **Data plane**: Authenticated streaming access to model files with `Accept-Ranges: bytes` and HTTP `206 Partial Content` support, plus SHA-256 checksum headers for integrity verification.
- **Metadata store**: SQLite database (WAL mode) storing structured metadata, versions, hashes, device/project/key records, and audit events. Model weights are **never** stored in SQLite blobs, Git, or Docker image layers.
- **Managed storage**: Dedicated directory on the Windows PC (`E:\ModelVault\models`), addressed by opaque relative paths derived from server-controlled IDs to prevent path traversal.
- **Mode B inference adapter**: Manages a CPU-compatible inference runtime (candidate: `llama.cpp` server/CLI) on the Windows PC, exposing authenticated streaming inference endpoints.

### 3.2 Mac Client & Local Inference (`cli/`, `dashboard/`, Mac agent/adapter)
- **API client**: Connects to the Windows server using a device-scoped API key, handles server-offline states cleanly, and surfaces explicit connection errors.
- **Mode A loader & runtime adapter**: Fetches model bytes over authenticated HTTP streams into RAM (evaluating RAM disk / `hdiutil`, memory buffer loaders, or named pipes in Phase 1). Releases allocated RAM on unload/exit. Performs **no intentional persistent weight writes** to the Mac SSD.
- **Pre-flight checker**: Estimates required memory (weights + KV cache + runtime overhead + safety margin), inspects macOS available memory / memory pressure, checks format/runtime compatibility, and blocks unsafe loads with a clear explanation.

### 3.3 Hybrid Mode Selector
Inputs:
- Model metadata (`format`, `size_bytes`, `quantization`, `architecture`, `declared_runtimes`)
- Mac telemetry (available unified memory, memory pressure, swap usage, installed runtime)
- Windows server telemetry (online/offline, CPU/RAM free, active loaded model, runtime availability)
- User preference (`auto` | `mac-local` | `pc-remote`)

Guarantees:
1. Manual selection is always honored if feasible; otherwise returns a structured error explaining why it cannot run.
2. Automatic recommendation **never** selects an unavailable or incompatible mode.
3. Every recommendation includes human-readable reasoning and rejection reasons for unavailable modes.

## 4. Candidate Technology Stack Evaluation

| Layer | Candidate | Rationale | Key Limitations / Risks | Status |
|---|---|---|---|---|
| **Server Framework** | Python + FastAPI | Rapid development, strong typing (Pydantic), async streaming (`StreamingResponse`/SSE), native OpenAPI docs | Python GIL (irrelevant when inference runs in C++/Metal subprocess or native ext); large-file throughput must be benchmarked | **Preferred candidate** |
| **Metadata DB** | SQLite (WAL mode) | Zero external DB daemon on a 16 GB home PC; ACID; simple backups | Single-writer concurrency (fine for personal use); not suited for multi-node HA | **Preferred candidate** |
| **CLI** | Python (e.g., Typer/Click + `httpx`) | Shares language/schemas with server and ML tooling | Python 3.14 wheel availability check needed | **Preferred candidate** |
| **Dashboard** | React + TypeScript (Vite) | Rich UI for status, compatibility, streaming chat, key management | Adds Node build step; keep separate from server core | **Preferred candidate** |
| **Model Transfer** | Authenticated HTTP streaming + Range + SHA-256 | Standard, firewall-friendly, works cleanly across LAN/VPN, easy auth/audit per request | Overhead vs raw SMB; requires benchmarking in Phase 1 | **Preferred candidate** |
| **Mac Runtime** | `llama.cpp` (Metal) vs `MLX` / `MLX-LM` | Both target Apple Silicon Metal/GPU execution (do **not** claim Neural Engine utilization without evidence) | **GGUF** (`llama.cpp`) works cross-platform on both Mac Metal and Windows CPU; **MLX** is Mac-only and cannot run on Windows CPU. Compare only where model-format compatibility permits | **Benchmark in Phase 1** |
| **Windows Runtime** | `llama.cpp` (CPU, AVX2) | Native C++, minimal RAM overhead, strong quantized GGUF CPU performance, no GPU needed | Limited by i5-8400 6-core DDR4 bandwidth (~3–15 tok/s depending on size); no Intel UHD 630 dependency | **Preferred candidate (verify in Phase 1)** |
| **Windows Deployment** | Native Python service vs Docker Compose | Native avoids Docker Desktop/WSL2 RAM tax on a 16 GB PC; Docker eases reproducibility | On 16 GB RAM, WSL2/Docker Desktop consumes 1–4 GB overhead and adds bind-mount I/O overhead on Windows NTFS | **Prefer native for PoC; Docker Compose optional with external mounts** |

## 5. Key Data Flows

### Mode A: Mac-Local Inference (No Intentional Persistent Disk Copy)
1. Mac client checks `GET /api/v1/health` and fetches model metadata `GET /api/v1/models/{id}`.
2. Pre-flight check verifies Mac runtime supports the model format and Mac has sufficient unified memory (weights + KV cache + headroom).
3. Mac client requests `GET /api/v1/models/{id}/files/{file_id}` (or Range chunks) with `Authorization: Bearer <api_key>`.
4. Windows server verifies key hash, device status, `model:read` permission, writes an audit event, and streams bytes from managed storage with SHA-256 verification metadata.
5. Mac transfers bytes into memory (RAM-backed mechanism validated in Phase 1), verifies SHA-256 incrementally during transfer, loads into the M5 runtime, and executes inference locally.
6. On unload or exit, memory/RAM-backed storage is released cleanly.

### Mode B: Windows PC Remote Inference
1. Mac client sends `POST /api/v1/inference/chat` (or `/completions`) with `Authorization: Bearer <api_key>`, `mode: "pc-remote"`, and `stream: true`.
2. Windows server verifies key hash, `inference:run` permission, checks model availability and Windows RAM headroom, and records an audit event.
3. Windows CPU runtime loads model (or reuses already-loaded model) and streams generated tokens back via Server-Sent Events (SSE).
4. Client renders tokens incrementally and handles disconnection/cancellation gracefully.

## 6. Failure Handling & Availability

- **Windows PC offline / sleeping**: Mac client detects timeout/connection refusal cleanly and marks Mode B and un-loaded Mode A models as `server_offline` with actionable error messages.
- **Interrupted model transfer**: Range requests allow verifying chunk integrity; incomplete RAM buffers are discarded immediately—no corrupted partial files are left on Mac storage.
- **Memory exhaustion risk**: Pre-flight checks reject loads exceeding configurable memory budgets before streaming gigabytes over LAN.
- **Runtime mismatch**: Unsupported format/runtime combinations fail fast with explicit compatibility details.
