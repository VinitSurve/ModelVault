# Live Cross-Machine End-to-End Verification Results (`v0.2.0`)

- **Date:** 2026-12-25
- **Windows Server:** Windows 10 Pro (`192.168.0.108:18080`), `modelvault-server 0.2.0`, SQLite WAL (`E:\modelvault\e2e\mv.db`), `llama.cpp b13710` CPU (`-t 6`), HTTPS/TLS with SHA-256-pinned cert (`b8100c30...b288c2`)
- **Mac Client:** MacBook Air M5 (`arm64`, 16 GB unified memory), `modelvault` CLI `0.2.0`, `llama.cpp b13710` Metal (`MTL0: Apple M5`), modern `diskutil image attach --noMount` RAM disk
- **Model:** `qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` bytes / `468.64 MiB`, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`)

## 12-Step Live E2E Checklist (All Passed)
| Step | Verification | Measured Result |
|---:|---|---|
| 1 | TLS cert fingerprint verification | **PASS** (`b8100c3017e56551...`) |
| 2 | `modelvault doctor` | **PASS** |
| 3 | `modelvault models register` | **PASS** (`qwen2.5-0.5b-e2e`) |
| 4 | `modelvault models verify` (SHA-256) | **PASS** (`74a4da8c9fdbcd15...`, status `ready`) |
| 5 | Register Mac device & create scoped key | **PASS** (prefix `mv_live_49102cfa`, least-privilege) |
| 6 | Least-privilege check (scoped key denied `/keys`) | **PASS** (`403`) |
| 7 | Hybrid mode recommendation (`auto`) | **PASS** (`mac-local` recommended with explanation) |
| 8 | Mode B (`pc-remote`): load → stream chat → unload | **PASS** (`0.808 s` load, `TTFT 0.528 s`, **`49.5 tok/s`**, unloaded to `idle`) |
| 9 | Mode A (`mac-local`): 4-stream HTTPS Range → RAM disk → Metal load → stream chat → unload | **PASS** (`61.11 s` total wall-clock incl. transfer & verify, `0.432 s` warm load, `656.61 MiB` RSS, `TTFT 0.048 s`, **`211.5 tok/s`**, detached `/dev/disk4`) |
| 10 | Mac storage cleanup verification | **PASS** (RAM disk detached, `0` `.gguf` files in repo/`~/.cache`/`/tmp`) |
| 11 | Revoke scoped key → confirm denied | **PASS** (non-zero exit / `401`) |
| 12 | Audit log check (completeness + secret hygiene) | **PASS** (`0` leaked keys; recorded `auth.failed`, `auth.forbidden`, `device.registered`, `inference.chat`, `inference.model_loaded`, `inference.model_unloaded`, `key.created`, `key.revoked`, `model.file_stream`, `model.registered`, `model.verified`) |

## Transfer Throughput Improvement vs. Phase 1 PoC
- Phase 1 PoC (`poc_exp_b_server.py` 1 MiB sync chunks): `120.55 s` (`3.89 MiB/s`) for `468.64 MiB`.
- Production `server/` (`2 MiB` streaming chunks + `httpx` parallel Range): **`~61.11 s` total incl. RAM-disk setup & SHA-256 verify (~`7.67–7.8 MiB/s`)**, nearly matching the `8.01 MiB/s` raw RAM-to-RAM TLS ceiling measured by `lan_bench.py`.

*(Note: `HomeVault` remained completely untouched throughout. Temporary E2E server was stopped after completion.)*
