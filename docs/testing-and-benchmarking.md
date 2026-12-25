# Testing & Benchmarking Guide

## Testing Philosophy
Track project progress strictly by **verified functionality**, not lines of code or file count. Distinguish:
- **Unit tests:** Auth hashing, scope enforcement, path-traversal guards, range parsing, compatibility checks, hybrid mode selector rules.
- **Integration tests:** FastAPI endpoints, SQLite migrations, Range streaming with SHA-256, revocation & rotation, audit event creation, offline/timeout handling.
- **End-to-end / hardware benchmarks:** Real MacBook Air M5 Mode A loading & inference, real Windows i5-8400 CPU Mode B inference, real LAN transfer measurements.

## Required Metrics for Phase 1 Benchmarks

### LAN Baseline
- Raw throughput (MB/s and Mbps) via `iperf3` (both directions, TCP single-stream and 4-stream).
- HTTP streaming throughput via test payload served by Windows PC (100 MB–1 GB dummy file).
- Latency (ping RTT min/avg/max/jitter) and packet loss.

### Experiment A (Mode A — Mac-Local Remote Weight Access)
- Model identity, format, quantization, exact file size (bytes), SHA-256.
- Loader mechanism tested (RAM disk vs memory buffer vs SMB/network mount).
- Transfer duration & effective throughput (MB/s).
- Model load time after bytes are in RAM (s).
- Mac memory before load, peak RSS during load, steady-state RSS during inference, and after unload.
- Swap before/peak/after (`sysctl vm.swapusage`) and `memory_pressure`.
- Disk activity check (confirm no persistent model-weight files written in app/home/tmp/cache directories).
- Prompt tokens/sec, generation tokens/sec, time to first token (TTFT).
- Output correctness check (deterministic prompt, temperature 0, compare against baseline).

### Experiment B (Mode B — Windows PC CPU Remote Inference)
- Model identity, format, quantization, exact file size.
- Windows runtime version & build flags (confirm CPU/AVX2, no GPU).
- Windows load time (s) and idle vs loaded RAM usage.
- TTFT, prompt eval tok/s, generation tok/s (CPU).
- Streaming verification (SSE token deltas arrive incrementally, not buffered at end).
- Auth verification (missing key → 401, revoked key → 401, wrong scope → 403, valid key → 200).
- Repeatability (3 consecutive runs) and error handling (invalid model, server restart/offline).

## Storing Benchmark Results
- Raw dumps (`*.json`, `*.csv`) go in `benchmark_results/` (gitignored).
- Curated, verified summaries go in `experiments/` documentation commits so results stay reproducible and reviewable.
