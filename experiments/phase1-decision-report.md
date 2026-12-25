# Phase 1 — Technical Feasibility Decision Report

- **Date:** 2026-12-25
- **Scope:** Hardware inspection, TLS bidirectional LAN benchmark, Experiment B (Mode B Windows CPU), Experiment A (Mode A Mac-local M5 RAM disk + Metal).
- **Test Model (Apples-to-Apples):** `qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` bytes / `468.64 MiB`, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`)
- **Runtime (Identical Build):** `llama.cpp` `1.2.0-dev (build 13710, commit 5090ef288)` on both Windows `x86_64` CPU and macOS `arm64` Metal (`MTL0: Apple M5`).

## 1. Side-by-Side Comparison (Measured Facts)

| Metric | Mode A — Mac-Local M5 (`MTL0`) | Mode B — Windows PC CPU (`i5-8400`, 6T) | Ratio / Takeaway |
|---|---:|---:|---|
| **Cold start (ready to chat)** | `127.59 s` (`120.55 s` transfer + `7.04 s` load) | **`0.997 s`** (already local on `E:\`) | Mode B is **128× faster to start** on current LAN |
| **Warm TTFT** | **`9–22 ms`** (`356 ms` first warmup) | `391–753 ms` (incl. LAN/TLS) | Mode A is **~25–40× lower latency** once loaded |
| **Cold prompt eval** | **`1,438–2,484 tok/s`** (`123` warmup) | `263–280 tok/s` | Mode A is **~5–9× faster** |
| **Generation speed** | **`225.0–229.3 tok/s`** | `46.7–51.2 tok/s` (median `50.4`) | Mode A is **~4.5× faster** |
| **Peak process RSS** | `659.95 MiB` *(+ `468.64 MiB` RAM disk = **`~1.13 GiB` total**)* | **`508.87 MiB`** (`207.13 MiB` private) | RAM disk adds double-buffering overhead |
| **OS free / swap impact** | Swap `-32 MB` delta; compressor `+3.21 GiB` activity | `-501.9 MiB` free RAM delta | Monitor Mac compressor & swap closely |
| **Persistent weight copy on Mac** | **None** (`[]` `.gguf` found post-teardown) | N/A (authoritative copy on `E:\`) | App-level guarantee **proven** |
| **Auth / TLS / Range checks** | SHA-256 verified over 4-stream HTTPS Range | `401` / `403` / `404` / `TimeoutError` / SSE verified | All security checks passed |

## 2. Biggest Architectural Discovery: Network Bottleneck
Both sides of the LAN are currently bottlenecked:
1. **Windows PC Ethernet:** `Realtek PCIe GbE Family Controller` is negotiated at **`100 Mbps`** (hard cap ~`11–12 MiB/s` — likely a 100 Mbps router port, Cat5/4-wire cable, or NIC setting).
2. **MacBook Air Wi-Fi:** `2.4 GHz 802.11n` (20 MHz, `144 Mbps` PHY).
3. **Measured HTTPS throughput:**
   - Raw RAM-to-RAM (`lan_bench.py`): `5.78 MiB/s` (1-stream) / **`8.01 MiB/s`** (4-stream, **`+38.6%` faster**).
   - End-to-end file-to-RAM-disk (`poc_exp_a_mac.py` via FastAPI/Uvicorn TLS): **`3.89 MiB/s`** (`120.55 s` for `468.64 MiB`!).

> **Impact:** Until the LAN is upgraded (1 Gbps Ethernet on Windows + 5 GHz Wi-Fi or Ethernet on Mac) **and** streaming overhead is tuned (larger chunk size / async file reader / sendfile), **Mode A is only fast for warm multi-turn sessions or small models**, whereas **Mode B starts in <1 s** for quick one-off queries.

## 3. Preliminary Practical Model Size Ceilings (Before Testing Larger Models)
*(Estimated from measured overhead + 16 GB system limits; must be validated experimentally before raising limits.)*
- **Mode A (MacBook Air M5, `12,124 MiB` Metal budget, RAM disk double-buffering):**
  - If using RAM disk (up to ~`2×` file size memory footprint + KV cache + OS headroom, and note baseline swap was already `1.6–1.95 GB`): safe conservative ceiling is **`~3–4 GiB`** quantized models (**not** 7–8 GiB!).
  - **Key optimization to investigate in Phase 2/4:** Evaluate `hdiutil`/`diskutil` RAM disk vs a **streaming/direct memory-buffer or unlinked file descriptor approach** (or deleting the RAM disk file immediately after non-mmap load / `-no-mmap` comparison) to eliminate double-buffering!
- **Mode B (Windows PC `i5-8400`, `11.0 GB` free RAM alongside `HomeVault`, CPU-only):**
  - Memory fits up to **`~6–8 GiB`** quantized models, **however** DDR4 CPU generation speed scales roughly inversely with active parameter count (0.5B hit `50 tok/s`, so 3B will be ~`8–12 tok/s` and 7B likely ~`3–6 tok/s` — needs testing if larger models are desired).

## 4. Recommended ADR Updates (Pending User Review)
1. **ADR-0002 (Stack Selection):** **Keep** FastAPI + SQLite + Python + `llama.cpp` (`b13710+`) for GGUF cross-platform Mode A/B. Note: `poc_exp_b_server.py` Python sync generator yielded `3.89 MiB/s` vs `8.01 MiB/s` raw — Phase 2 file streaming **must** benchmark larger chunk sizes, `aiofiles`/sendfile, or HTTP/2 / parallel Range optimization to avoid wasting LAN bandwidth.
2. **ADR-0004 (Mac-Local RAM-Backed Loading):** **Validated as feasible** with RAM disk (`hdiutil` → switch to `diskutil image attach --noMount`), **with documented double-buffering (~`2.4×` measured on 0.5B)**. Recommend enforcing a strict pre-flight budget check including `(2.0 × file_size) + kv_cache + safety_margin` until double-buffering is eliminated.
3. **ADR-0005 (Storage & Formats):** Lock **`E:\ModelVault\`** (`310.25 GB` free) as the Windows repository root, strictly isolated from `HomeVault`. Lock **GGUF** as the primary Phase 2–4 hybrid format. Defer `MLX` / `Safetensors` benchmarking until after core Phase 2–3 server & auth are working.
4. **Transport Security:** Ephemeral self-signed SAN certificate pinned by SHA-256 fingerprint worked seamlessly with zero global trust-store pollution. Phase 2 should support configurable TLS certs (`--ssl-certfile`/`--ssl-keyfile`) from day one, keeping the server strictly on the Private LAN profile.

## 5. Recommended Next Steps (Stop for Review Before Phase 2)
1. **Hardware check (user action, high ROI):** Inspect why Windows `Realtek PCIe GbE` negotiated `100 Mbps` (cable/router port) and move MacBook Air from 2.4 GHz `802.11n` to 5 GHz Wi-Fi (or USB-C Ethernet). Re-run `lan_bench.py` afterward to measure the jump!
2. **Approve Phase 2 scope:** Build the real core server (`server/`) with SQLite registry, `E:\ModelVault\models` safe path resolution, authenticated HTTP Range streaming (tuned for max throughput!), health/status endpoints, TLS support, and automated pytest coverage — **without** touching `HomeVault`.
