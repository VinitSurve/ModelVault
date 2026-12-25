# MacBook Air M5 — Phase 1 Baseline

- **Date:** 2026-12-25
- **Machine:** MacBook Air (`arm64`, Apple M5, `RELEASE_ARM64_T8142`)
- **OS:** macOS 27.2.1 (Build `26B131`)

## Observed Network State
Commands run: `ifconfig en0`, `networksetup -listallhardwareports`, `route -n get default`, `system_profiler SPAirPortDataType`, `arp -a`.

- **Active interface:** `en0` (Wi-Fi), IP `192.168.0.104/24`, gateway `192.168.0.1`, MTU `1500`
- **PHY Mode:** `802.11n`
- **Channel:** `1` (**2.4 GHz, 20 MHz**)
- **Signal / Noise:** `-32 dBm / -82 dBm`
- **Transmit Rate:** **144 Mbps** (MCS Index `15`)
- **Security:** WPA2 Personal
- **Available Ethernet adapters:** `en2`, `en3` (not active)

> **Key engineering implication:** At a 144 Mbps PHY rate on 2.4 GHz 802.11n, practical TCP throughput is typically far below Gigabit Ethernet (exact throughput to be measured with Windows PC). Mode A cold-loading of multi-GB models will be heavily network-bound unless the Mac moves to 5 GHz Wi-Fi or wired Ethernet.

## Observed Memory & Swap Baseline (Idle, No Model Loaded)
Commands run: `sysctl hw.memsize vm.swapusage`, `memory_pressure -Q`, `vm_stat`.

- **Total unified memory:** `17179869184` bytes (16 GB, page size `16384` bytes)
- **System-wide memory free percentage:** `38%`
- **Swap baseline:** `total = 2048.00M  used = 1622.19M  free = 425.81M  (encrypted)`
- **Key `vm_stat` snapshot:** free `9316` pages, active `193497`, inactive `191386`, speculative `1320`, wired `150305`, file-backed `125328`, anonymous `260875`

> **Key engineering implication:** macOS already had ~1.62 GB of swap used **before** running any inference experiment. All Experiment A runs must record swap **delta** and **peak memory during loading**, not raw swap totals alone.

## Observed Tools
- Present: `openssl` (`/usr/bin/openssl`), `curl` (`/usr/bin/curl`), `python3` (`3.14.7`), `uv` (`0.13.7`), `node` (`v24.21.0`), `git` (`2.54.0`), `docker` (`29.9.2`), `pytest` (`9.2.0`), `brew` (`7.0.21`)
- Missing (as of baseline): `mkcert`, `iperf3`, `ruff`, `mlx`, `mlx_lm`, `llama_cpp`, `llama-cli`, `llama-server`, `ollama`, `safetensors`, `uvicorn`, `httpx`
