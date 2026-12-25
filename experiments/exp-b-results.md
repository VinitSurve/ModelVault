# Experiment B — Windows PC CPU Remote Inference Results (Measured)

- **Date:** 2026-12-25
- **Host:** Windows 10 Pro (`10.0.19045`, Build `19045`), Intel Core `i5-8400` (`6C/6T` @ `2.80 GHz`), `16,263 MB` RAM, Intel UHD 630 (CPU-only, no GPU offload)
- **Runtime:** `llama-server.exe` `1.2.0-dev (build 13710, commit 5090ef288)`, Clang 22.1.8, Windows `x86_64` CPU (`llama-b13710-bin-win-cpu-x64.zip`), bound to `127.0.0.1:18081` (`-c 2048 -t 6`)
- **API Wrapper:** `experiments/poc_exp_b_server.py` (FastAPI `0.168.4`, Uvicorn `0.58.0`, HTTPX `0.29.0`, Python `3.12.10` in isolated `E:\modelvault\exp1\.venv`)
- **Transport:** HTTPS/TLS (`https://192.168.0.108:18080`, pinned PoC cert `sha256_der=b8100c30...b288c2`) + ephemeral SHA-256-hashed test keys
- **Model:** `qwen2.5-0.5b-instruct-q4_k_m.gguf` — `491,400,032` bytes (`468.64 MiB`), SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` (**verified match**)
- **Raw JSON dump:** `benchmark_results/exp_b_win_cpu_20261225.json` (gitignored)

## Authentication & Error Handling Matrix
| Test | Expected | Actual |
|---|---|---|
| `GET /api/v1/health` (no auth) | `200` | **`200`** |
| `GET /api/v1/status` (full key) | `200` | **`200`** (`llama_backend_healthy: true`) |
| `GET /api/v1/models` (missing key) | `401` | **`401`** |
| `GET /api/v1/models` (invalid key) | `401` | **`401`** |
| `GET /api/v1/models` (read-only key) | `200` | **`200`** |
| `HEAD /api/v1/models/{id}/file` (read-only key) | `403` | **`403`** |
| `POST /api/v1/inference/chat` (read-only key) | `403` | **`403`** |
| `POST /api/v1/inference/chat` (unknown model) | `404` | **`404`** |
| `GET /api/v1/health` on unreachable port `18999` (`2.0 s` timeout) | Clean error | **`TimeoutError`** |

## Load Time & Memory Footprint
| Metric | Measured Value |
|---|---|
| Idle OS free RAM (before launch) | `11,522,048 KB` (`10.99 GiB` / `16,653,172 KB` total) |
| Load time (`llama_win.log` monotonic) | **`0.997 s`** |
| `llama-server.exe` `WorkingSet64` | **`508.87 MiB`** (`533,585,920` bytes) |
| `llama-server.exe` `PeakWorkingSet64` | **`508.87 MiB`** (`533,590,016` bytes) |
| `llama-server.exe` `PrivateMemorySize64` | **`207.13 MiB`** (`217,190,400` bytes) |
| Post-load OS free RAM | `11,008,084 KB` (`-501.9 MiB` delta) |
| Post-load OS RAM used (via `/api/v1/status`) | `34.2%` (`11.22 GB` available) |

## Controlled Inference Results (3 Repeats × 3 Prompts, `temp=0`, `seed=42`, `max_tokens=128`)
| Run | Prompt | TTFT (s) | Total (s) | Prompt Eval (tok/s) | Generation (tok/s) | Chunks | Stream Spread (s) | `cache_n` |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | `factual` | `0.571` | `1.750` | `278.9` (`n=43`) | **`50.4`** (`n=61`) | 60 | `1.177` | 0 |
| 1 | `structured` | `0.620` | `0.649` | `262.8` (`n=23`) | **`51.2`** (`n=14`) | 13 | `0.026` | 24 |
| 1 | `reasoning` | `0.605` | `3.418` | `280.4` (`n=41`) | **`46.7`** (`n=128`) | 128 | `2.813` | 24 |
| 2 | `factual` | `0.615` | `2.608` | `48.1` (`n=1`) | **`50.4`** (`n=94`) | 93 | `1.818` | 42 |
| 2 | `structured` | `0.753` | `0.855` | `53.4` (`n=1`) | **`50.6`** (`n=14`) | 13 | `0.102` | 46 |
| 2 | `reasoning` | `0.648` | `3.212` | `278.2` (`n=41`) | **`49.7`** (`n=128`) | 128 | `2.526` | 24 |
| 3 | `factual` | `0.410` | `2.195` | `45.1` (`n=1`) | **`50.2`** (`n=94`) | 93 | `1.785` | 42 |
| 3 | `structured` | `0.391` | `0.743` | `46.0` (`n=1`) | **`50.9`** (`n=14`) | 13 | `0.348` | 46 |
| 3 | `reasoning` | `0.748` | `3.465` | `276.6` (`n=41`) | **`47.8`** (`n=128`) | 128 | `2.716` | 24 |

### Key Observations
- **Generation speed (CPU `i5-8400`, 6 cores):** **`46.7–51.2 tok/s`** (median **`50.4 tok/s`**) on `Qwen2.5-0.5B Q4_K_M`.
- **Cold prompt eval:** **`262.8–280.4 tok/s`**.
- **Incremental SSE streaming verified:** `60–128` token deltas arrived smoothly across `1.18–2.81 s`.
- **Honest correctness & repeatability findings:**
  - `factual` Run 1 (`cache_n=0`) gave an accurate SYN / SYN-ACK / ACK summary; Runs 2 & 3 (`cache_n=42`) shifted to an inaccurate explanation (repeated identically between runs 2 and 3). This demonstrates that **repeated-output consistency is sensitive to KV prompt-cache state** and does **not** imply determinism or factual accuracy on a 0.5B model.
  - `structured` returned valid JSON `["Red", "Blue", "Yellow"]` identically in all 3 runs, though wrapped in markdown fences and Title Case instead of bare lowercase JSON.
  - `reasoning` started correctly identically across all 3 runs but hit `max_tokens=128` before printing the final integer.
- **Note on PS 5.1 & verbosity:** `llama-server.exe --version` prints to `stderr` (fixed in `3c8bf39`); default `verbosity=3` omits AVX2/buffer detail lines (can be raised with `-lv 4` in future diagnostics).
- **Troubleshooting note:** Ephemeral key transcription from the CRD Consolas screenshot required checking `0`/`O` and `L`/`l` ambiguity once; fixed cleanly against `/api/v1/models`.
