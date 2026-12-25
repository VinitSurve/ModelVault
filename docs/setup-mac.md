# Mac Setup Guide (Client & Mode A Local Inference)

> **Status:** Reflects locally observed MacBook Air environment in Phase 0. Inference runtimes are not yet installed.

## Observed Environment (Phase 0)
- **Hardware:** Apple M5 (`RELEASE_ARM64_T8142`, `arm64`), 16 GB unified memory
- **OS:** macOS 27.2.1 (`26B131`)
- **Storage:** `/System/Volumes/Data` — 460 GiB total, 320 GiB used, 114 GiB free
- **Installed tools:**
  - Homebrew `7.0.21`
  - `uv 0.13.7`
  - Python `3.14.7`
  - Node `v24.21.0`
  - Git `2.54.0`
  - Docker `29.9.2`
  - `pytest 9.2.0` (`fastapi`, `pydantic` present globally)
- **Not yet installed:** `mlx`, `mlx_lm`, `llama_cpp`, `llama-cli`, `llama-server`, `ollama`, `safetensors`, `uvicorn`, `httpx`, `ruff`, `iperf3`

## Python Environment Strategy
Because Python 3.14.7 is installed globally, ML wheels (`mlx`, `mlx-lm`, `llama-cpp-python`) may or may not publish prebuilt `cp314` `arm64` wheels yet. Use `uv` to manage an isolated project virtualenv in Phase 1 (do **not** install ML packages globally):
```bash
# Example for Phase 1 once validated:
uv venv --python 3.12 .venv
source .venv/bin/activate
```

## No-Persistent-Weights Policy (Mode A)
- Do **not** configure default Hugging Face (`~/.cache/huggingface`) or MLX disk caches for ModelVault-managed models.
- Always set `HF_HUB_OFFLINE=1` or avoid HF Hub loaders for ModelVault runtime execution.
- ModelVault's Mode A loader will fetch bytes from the Windows server into RAM only and release memory on unload/exit.
- Remember: macOS may still write to SSD swap under memory pressure. Monitor `sysctl vm.swapusage` and `memory_pressure` during Phase 1 experiments.

## Useful Mac Diagnostics
```bash
sysctl hw.memsize vm.swapusage
memory_pressure -Q
networksetup -getairportnetwork en0 2>/dev/null || true
```
