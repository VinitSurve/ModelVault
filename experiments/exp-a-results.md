# Experiment A — Mac-Local M5 Remote-Weight Access Results (Measured)

- **Date:** 2026-12-25
- **Client / Compute Host:** MacBook Air M5 (`RELEASE_ARM64_T8142`, `arm64`), 16 GB unified memory (`17,179,869,184` bytes), macOS 27.2.1 (`26B131`)
- **Central Source:** Windows 10 Pro (`https://192.168.0.108:18080`, `poc_exp_b_server.py`, pinned cert `sha256_der=b8100c30...b288c2`)
- **Runtime:** `llama-server` `1.2.0-dev (build 13710, commit 5090ef288)`, AppleClang 21.0.0.21000101, Darwin `arm64` (`experiments/.local/bin/llama-b13710/llama-server`)
- **Metal Backend Verification (`--list-devices`):**
  ```text
  Available devices:
    MTL0: Apple M5 (12124 MiB, 12123 MiB free)
    BLAS: Accelerate (0 MiB, 0 MiB free)
  ```
  *(Note: Metal GPU execution is verified; **no Neural Engine utilization is claimed**.)*
- **Model:** `qwen2.5-0.5b-instruct-q4_k_m.gguf` — `491,400,032` bytes (`468.64 MiB`), SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`
- **Loading Strategy:** 4 parallel authenticated HTTPS `Range` streams directly into a `700 MB` macOS HFS+ RAM disk (`/Volumes/MV_RAMDISK`, `/dev/disk4`), followed by full SHA-256 verification and `llama-server -c 2048 -ngl 99` on `127.0.0.1:18091`.
- **Raw JSON dump:** `benchmark_results/exp_a_mac_m5_20261225.json` (gitignored)

## Transfer & Load Metrics
| Metric | Measured Value |
|---|---|
| Transfer bytes | `491,400,032` (`468.64 MiB`) |
| Transfer duration (`4` HTTPS Range streams) | **`120.549 s`** (~`2.0 min`) |
| End-to-end effective throughput | **`3.89 MiB/s` (`32.61 Mbps`)** |
| SHA-256 integrity verification | **PASS** (exact match) |
| Model load time (from RAM disk, Metal init) | **`7.039 s`** |
| Total cold-start time (transfer + load) | **`~127.59 s`** |

> **Why `3.89 MiB/s` vs `8.01 MiB/s` in `lan_bench.py`?** The end-to-end path adds Windows `E:\` disk reads, FastAPI/Uvicorn Python streaming overhead over TLS, HFS+ RAM-disk writes, and 2.4 GHz Wi-Fi contention.

## Memory, Double-Buffering, Swap & Disk Hygiene (0.25 s Polling)
| Phase | Samples | Peak `llama-server` RSS (MiB) | Peak Swap Used (MiB) | Min OS Free (%) |
|---|---:|---:|---:|---:|
| Baseline (pre-run) | — | `0.00` | `1,950.44` | `56.0%` |
| `ramdisk_create` (700 MB) | 10 | `0.00` | `1,950.44` | `52.0%` |
| `transfer` (468.64 MiB written) | 447 | `0.00` | `1,926.44` | `45.0%` |
| `model_loading` | 21 | **`647.52`** | `1,926.44` | **`41.0%`** |
| `inference` | 13 | **`659.95`** | `1,926.44` | **`41.0%`** |
| `teardown` (stopped & detached) | 4 | `0.00` | `1,918.44` | `44.0%` |

- **Double-buffering observed:** The RAM disk holds the `468.64 MiB` GGUF file while `llama-server` holds **`659.95 MiB` RSS** simultaneously (`~1.13 GiB` total ≈ **`2.4×` model file size** for this 0.5B model). On larger models, keeping both the RAM-disk copy and the runtime/Metal mapping alive significantly compresses the usable 16 GB budget (and `MTL0`'s `12,124 MiB` reported working-set limit).
- **Swap delta:** `-32.0 MB` (`1,950.44 → 1,918.44 MiB`). Swap did **not** increase during this small 0.5B test, though **`Pages stored in compressor`** rose from `536,041` → `746,385` (`+210,344` pages ≈ `+3.21 GiB` compressed activity — we still do **not** claim zero OS SSD writes in general).
- **Intentional persistent disk check:** `[]` — zero `.gguf` files found in repo, `~/.cache`, or `/tmp` after teardown; `/Volumes/MV_RAMDISK` verified detached.

## Controlled Inference Results (3 Repeats × 3 Prompts, `temp=0`, `seed=42`, `max_tokens=128`)
| Run | Prompt | TTFT (s) | Total (s) | Prompt Eval (tok/s) | Generation (tok/s) | `cache_n` |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `factual` | `0.3559` | `0.6672` | `123.0` (`n=43`, cold/warmup) | **`227.6`** (`n=73`) | 0 |
| 1 | `structured` | `0.0215` | `0.0742` | `1,437.9` (`n=23`) | **`226.2`** (`n=14`) | 24 |
| 1 | `reasoning` | `0.0218` | `0.5755` | `2,483.8` (`n=41`) | **`227.5`** (`n=128`) | 24 |
| 2 | `factual` | `0.0096` | `0.3213` | `224.0` (`n=1`) | **`227.8`** (`n=73`) | 42 |
| 2 | `structured` | `0.0094` | `0.0621` | `229.0` (`n=1`) | **`228.2`** (`n=14`) | 46 |
| 2 | `reasoning` | `0.0219` | `0.5753` | `2,481.4` (`n=41`) | **`227.6`** (`n=128`) | 24 |
| 3 | `factual` | `0.0093` | `0.3192` | `229.5` (`n=1`) | **`229.3`** (`n=73`) | 42 |
| 3 | `structured` | `0.0100` | `0.0630` | `223.4` (`n=1`) | **`225.0`** (`n=14`) | 46 |
| 3 | `reasoning` | `0.0223` | `0.5761` | `2,457.6` (`n=41`) | **`227.3`** (`n=128`) | 24 |

### Correctness & Repeatability
- **Cross-run output consistency (under `temp=0`, `seed=42`, same loaded session):** `factual`, `structured`, and `reasoning` each produced identical text across all `3` repeated runs (`1` unique output per prompt). This demonstrates **repeated-output consistency** for this run configuration, **not** universal cross-platform or cross-cache determinism.
- `factual`: Accurate SYN / SYN-ACK / ACK explanation in all 3 runs.
- `structured`: Valid JSON `["Red", "Blue", "Yellow"]` in markdown fences (Title Case rather than bare lowercase JSON — minor 0.5B instruction drift, matching Windows output).
- `reasoning`: Identical valid setup, truncated at `max_tokens=128` before final integer `4`.

### Note on `MLX` Comparison & Deprecations
- `MLX` / `mlx-lm` was **not** benchmarked in this run because the cross-platform test model is GGUF (incompatible with native MLX). A separate MLX-compatible model test can be scheduled later once format support expands.
- `hdiutil attach -nomount` emitted a deprecation warning on macOS 27.2.1 favoring `diskutil image attach --noMount`; Phase 2+ Mac adapter should use the modern command.
- Default `llama-server` `verbosity=3` omits Metal per-layer init lines; `--list-devices` verified `MTL0: Apple M5`. Future diagnostics should pass `-lv 4` or inspect `MTL0` offload counters.
