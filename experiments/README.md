# Phase 1 — Technical Feasibility Experiments

> **Status:** **Completed (2026-12-25).** See measured reports below:
> - [mac-baseline.md](mac-baseline.md)
> - [windows-baseline.md](windows-baseline.md)
> - [lan-benchmark-results.md](lan-benchmark-results.md)
> - [exp-a-results.md](exp-a-results.md)
> - [exp-b-results.md](exp-b-results.md)
> - [phase1-decision-report.md](phase1-decision-report.md)
> - [e2e-results.md](e2e-results.md) *(live `v0.2.0` 12-step cross-machine E2E)*

Phase 1 de-risks the two hardest engineering unknowns **before** building the full platform.

## Prerequisite: Hardware & LAN Baseline
1. Inspect the Windows PC directly using the checklist in [../docs/setup-windows.md](../docs/setup-windows.md) (OS, CPU flags, RAM free, drive letter/free space, Ethernet link speed, LAN IP).
2. Confirm MacBook Air M5 Wi-Fi/Ethernet link rate and reserve a static DHCP lease for the Windows PC.
3. Measure raw LAN throughput (Windows → Mac and Mac → Windows) using `iperf3` (1 stream & 4 streams) and a 500 MB–1 GB HTTP streaming payload.
4. Check Python wheel availability on macOS 27.2.1 (`arm64`) for `llama-cpp-python`, `mlx`, and `mlx-lm` (comparing Python 3.14.7 vs. Python 3.12/3.13 via `uv`).

## Experiment A — Mode A (Mac-Local Remote-Weight Access PoC)
**Goal:** Prove that a small model stored on the Windows PC can be loaded into MacBook Air M5 RAM over authenticated HTTP access and executed on the M5 **without intentionally persisting model weights to the Mac SSD**.

### Test Model (Initial)
- A small quantized GGUF model (e.g., `~400 MB – 1.0 GB`, Q4_K_M, such as a 0.5B–1.5B instruct model) stored strictly on the Windows PC.
- Do **not** start with 7B+ models.

### Approaches to Compare
1. **RAM-disk mount (`hdiutil` RAM volume)**: Stream model over authenticated HTTP Range requests into a RAM volume, verify SHA-256, run `llama.cpp` with Metal, measure peak memory (checking for double-buffering!), unmount cleanly.
2. **Direct memory-buffer / pipe loading** (if supported cleanly by `llama.cpp` or bindings without double-copying): Evaluate feasibility and complexity.
3. **Network-backed mount baseline (e.g., SMB)** *(optional comparison only)*: Measure load latency, `mmap` stalls, and failure behavior on network disconnect.
4. **Bonus runtime comparison (if GGUF PoC succeeds)**: Evaluate `MLX` / `MLX-LM` with a small MLX-compatible model loaded from a RAM volume to compare Metal speed and memory footprint against `llama.cpp`.

### Measurements & Pass Criteria
- Record every metric listed in [../docs/testing-and-benchmarking.md](../docs/testing-and-benchmarking.md), including **peak memory during model loading** (checking for RAM-disk + runtime double-buffering), memory pressure, disk activity, and swap delta.
- Verify actual Metal/GPU execution in runtime logs/telemetry; do **not** claim Neural Engine utilization without evidence.
- Compare `llama.cpp` Metal and `MLX` only where model-format compatibility permits.
- Verify output validity and repeatability using controlled prompts and fixed generation settings (recording model hash, runtime version, quantization, and parameters), without relying exclusively on exact text equality.
- Verify zero intentional model-weight files written to app directories, `~/`, `~/.cache/`, or `/tmp`. Do **not** claim zero SSD writes if `vm.swapusage` increases.
- Verify peak memory stays safely within the 16 GB unified memory budget and drops back down after unload/detach.

## Experiment B — Mode B (Windows PC CPU Remote Inference PoC)
**Goal:** Prove that the Windows PC (`i5-8400`, 16 GB RAM, CPU-only) can load the same small GGUF model, enforce API-key authentication, and stream inference responses to the Mac over LAN.

### Steps
1. Place the same small GGUF model in Windows managed storage (outside Git).
2. Run a minimal authenticated FastAPI wrapper around `llama.cpp` CPU inference (`llama-server` or bindings with AVX2), using HTTPS with a locally trusted development certificate or isolated temporary test credentials (never production keys over plaintext HTTP).
3. From the Mac, test:
   - Missing key → `401`
   - Invalid/revoked key → `401`
   - Valid key without `inference:run` scope → `403`
   - Valid key with `inference:run` scope → streamed SSE tokens (`200`)
   - 3 consecutive repeatable runs
   - Clean error when server is stopped/offline or model ID is invalid

### Measurements & Pass Criteria
- Record Windows load time, idle vs loaded RAM, TTFT, prompt eval tok/s, generation tok/s.
- Confirm true incremental SSE streaming (not buffered until completion).
- Confirm reliable cleanup and error reporting across disconnects/restarts.

## Exit Criteria for Phase 1
Before moving to Phase 2 (Core Server), publish a decision summary documenting:
- Measured LAN throughput and estimated cold-load time for 1 GB, 4 GB, and 8 GB models.
- Selected Mode A loading strategy (or documented runtime limitation + alternative).
- Selected Mode A and Mode B runtime(s) with real tok/s and RAM numbers.
- Practical max model size ceilings for both 16 GB machines.
- Updated ADRs (`0002`, `0004`, `0005`) reflecting **tested facts**.
