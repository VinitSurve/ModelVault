# Known Limitations

This document tracks honest architectural, hardware, and runtime limitations. Updated as Phase 1 experiments produce real measurements.

## Hardware Constraints
- **Windows PC has no NVIDIA GPU** (`Intel UHD 630`): Mode B remote inference is CPU-only (`i5-8400`, 6 cores, 16 GB RAM). Large models will either be too slow for interactive chat or exceed available RAM.
- **Both machines have 16 GB RAM**: On both the Windows PC and MacBook Air M5, practical quantized model sizes are constrained by OS overhead, KV cache, and runtime buffers. Exact ceilings will be measured in Phase 1.
- **Mac SSD free space**: Observed locally at `114 GiB` available out of `460 GiB`. Reinforces avoiding permanent local weight copies.
- **Intermittent server availability**: The Windows PC is not guaranteed to be online 24/7. When offline, Mode B is unavailable and Mode A cannot fetch un-loaded models.

## Mode A ("No Persistent Weight Writes") Caveats
- **macOS swap is outside application control**: Under memory pressure, macOS can page anonymous RAM or RAM-disk pages to SSD swap. ModelVault can guarantee zero *intentional* persistent weight files and zero silent disk caches, **not** zero OS-level SSD writes.
- **Double-buffering risk**: If a runtime requires reading from a RAM disk and copies weights into heap/Metal buffers, peak memory usage can approach ~2× file size. Experiment A must measure this.
- **Transfer latency on load**: Cold-starting a Mode A model requires transferring model bytes over LAN into Mac RAM every time the model is not already resident in memory.

## Format & Runtime Limitations
- **No universal format support**:
  - `MLX` formats work only on Apple Silicon (Mode A), not Windows CPU (Mode B).
  - `Safetensors` cannot run directly in `llama.cpp` without conversion.
  - `GGUF` is the primary cross-platform candidate for both Mode A and Mode B, pending Phase 1 validation.
- **Python 3.14 wheel compatibility (unverified)**: The MacBook Air currently has Python 3.14.7 installed. ML libraries (`mlx`, `mlx-lm`, `llama-cpp-python`) may require Python 3.12 or 3.13 via `uv` if wheels are unavailable.

## Networking & Security Limitations (Initial Phases)
- **LAN-only initially**: Remote access outside the home network is deferred until after LAN stability is proven (ADR-0006).
- **Plaintext HTTP risk during local PoC**: Real production API keys must never be sent over plaintext HTTP. Use HTTPS with a locally trusted development certificate (or isolated temporary throwaway test credentials) during Phase 1 PoC, and enforce TLS or WireGuard for persistent use.
- **Manual model ingestion**: Automated downloading/syncing from Hugging Face or other registries is out of scope for the initial release.
- **Windows PC verified (2026-12-25)**: `100 Mbps` negotiated Ethernet link on `Realtek PCIe GbE Family Controller` (`192.168.0.108`), and MacBook Air M5 Wi-Fi is `802.11n` 2.4 GHz (`144 Mbps` PHY). Both ends bottleneck Mode A cold-loading until upgraded to 1 Gbps Ethernet / 5 GHz Wi-Fi.
- **Co-located Windows service**: `homevault.service` shares the Windows PC (`11.38 GB` RAM available at idle out of `16.26 GB` total).
