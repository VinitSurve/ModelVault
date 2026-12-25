# Known Limitations

This document tracks verified hardware, runtime, security, and UX limitations as of `v0.2.0` (2026-12-25).

## Hardware & Network Constraints
- **Windows PC has no NVIDIA GPU** (`Intel UHD 630`): Mode B remote inference is CPU-only (`i5-8400`, 6 cores, 16 GB RAM). Larger models will be slow or exceed available RAM.
- **Both machines have 16 GB RAM**: On both Windows (`11.38 GB` free idle alongside `HomeVault`) and MacBook Air M5 (`12,124 MiB` reported Metal working-set budget), practical model sizes are constrained by OS overhead, KV cache, and buffering.
- **Mac SSD free space**: Observed locally at `114 GiB` available out of `460 GiB`. Reinforces avoiding permanent local weight copies.
- **LAN hardware bottleneck (verified 2026-12-25)**: Windows Ethernet (`Realtek PCIe GbE`) negotiated **`100 Mbps`** and MacBook Air Wi-Fi is **2.4 GHz `802.11n` (`144 Mbps` PHY)**, capping measured TLS transfers at `~7.7–8.0 MiB/s` until upgraded to 1 Gbps Ethernet / 5 GHz Wi-Fi.
- **Intermittent server availability**: The Windows PC may sleep or power off; when offline, Mode B is unavailable and Mode A cannot fetch unloaded models.
- **Co-located Windows service**: `homevault.service` shares the Windows PC and must remain untouched.

## Mode A ("No Persistent Weight Writes") & Browser Limitations
- **macOS swap is outside application control**: Under memory pressure, macOS can page anonymous RAM or RAM-disk pages to SSD swap. ModelVault guarantees zero *intentional* persistent weight files and zero silent disk caches, **not** zero OS-level SSD writes. (In Experiment A, swap delta was `-32 MiB`, while compressed pages rose `+3.21 GiB`.)
- **RAM-disk double-buffering (measured)**: Holding the `468.64 MiB` GGUF file in a RAM disk while `llama-server` held `659.95 MiB` RSS consumed `~1.13 GiB` total (`~2.4×` file size). Pre-flight checks default to a conservative `2.4×` multiplier until a zero-double-buffer loader is validated.
- **Transfer latency on cold load**: Cold-starting `Qwen2.5-0.5B` (`468.64 MiB`) took `~61.1 s` total in `v0.2.0` E2E on the current LAN; multi-GB models take minutes until the LAN is upgraded.
- **Browser Mode A initiation limit**: Web browsers cannot create macOS RAM disks or load local model weights directly. To use Mode A from the dashboard's **Inference Studio**, you must first load the model on your Mac via the CLI (`modelvault inference load <slug> --mode mac-local`) and point Settings' Mac-local bridge URL at `http://127.0.0.1:18091`. Additionally, because the browser does not have Mac memory telemetry, the server's `auto` mode selector fails safe and treats Mode A as unavailable unless memory telemetry is supplied.

## Format & Runtime Limitations
- **No universal format support**:
  - `GGUF` is the verified cross-platform hybrid format for both Mode A (`llama.cpp-metal`) and Mode B (`llama.cpp-cpu`).
  - `MLX` formats are Mac-only (unbenchmarked in `v0.2.0`) and unsupported on Windows CPU.
  - `Safetensors` cannot run directly in `llama.cpp` without conversion.
- **Python runtime version**: The Mac has Python `3.14.7` globally, where older `mlx` releases lack `cp314` wheels. ModelVault isolates both `server/` and `cli/` in **Python `3.12`** virtualenvs via `uv`.
- **Small-model output accuracy**: `Qwen2.5-0.5B-Instruct` exhibits instruction drift and cache-sensitive wording variance (verified in Experiment B); repeat-output consistency across runs does not guarantee factual correctness.

## Networking & Security Limitations
- **LAN-only**: Remote access outside the home LAN is deferred to a future WireGuard VPN phase (ADR-0006). Never port-forward `8443` to the public internet.
- **Local TLS trust**: LAN HTTPS uses a locally generated SAN certificate pinned/trusted per client; clients must re-pin/regenerate if the Windows LAN IP changes.
- **Manual model ingestion**: Automated Hugging Face downloads are intentionally out of scope for `v0.2.0`.
