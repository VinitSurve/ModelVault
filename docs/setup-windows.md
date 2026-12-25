# Windows Setup Guide (Central Server)

> **Status:** Active production setup guide. Use `deploy\windows\setup.ps1` for isolated deployment under `E:\ModelVault\`.

## Target Machine (Verified 2026-12-25 via CRD)
- Microsoft Windows 10 Pro (`10.0.19045`, Build `19045`), `H110M-H`
- Intel Core `i5-8400` @ `2.80 GHz` (6 cores / 6 threads), `16,263 MB` RAM (`11,375 MB` available at idle), Intel UHD 630 (no NVIDIA GPU)
- Drives: `C:\` (`122.39 GB` free), `D:\` (`93.80 GB` free), **`E:\` (`310.25 GB` free — recommended storage root)**
- NIC: `Realtek PCIe GbE Family Controller`, IP `192.168.0.108/24`, profile `Private`, **negotiated link speed currently `100 Mbps`** (bottleneck!)
- Firewall: `Domain`, `Private`, `Public` all enabled (`NotConfigured` default inbound = block)
- Co-located service: `homevault.service` running in `C:\Users\Admin\Documents\HomeVault` — keep ModelVault isolated
- Tools verified: `uv`, `git 2.55.0`, `py` (`3.15.0`, `3.12.10`, `CPython 3.13.18`), `node`, `curl.exe`

## Phase 1 Inspection Checklist
Run these commands in PowerShell on the Windows PC to record verified facts:
```powershell
systeminfo | Select-String "OS Name|OS Version|Total Physical Memory|Processor"
Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM
Get-PSDrive -PSProvider FileSystem | Select-Object Name, Used, Free
Get-NetAdapter | Where-Object Status -eq "Up" | Select-Object Name, LinkSpeed
ipconfig /all
python --version
git --version
```

## Planned Directory Layout (Outside Git)
```text
E:\ModelVault\
├── models\       # MODELVAULT_STORAGE_DIR (authoritative weights; never in Git)
├── data\         # MODELVAULT_DB_PATH (SQLite database + WAL files)
└── logs\         # Rotating server logs
```

## Firewall Rule (LAN Only)
Once the Phase 1 server port is finalized (default `8000`), allow inbound TCP **only on the Private/Home network profile** — never Public:
```powershell
New-NetFirewallRule -DisplayName "ModelVault LAN API" `
  -Direction Inbound -Protocol TCP -LocalPort 8000 `
  -Action Allow -Profile Private
```

## Deployment Note: Native vs. Docker Compose
- **Recommended initially:** Native Python virtual environment on Windows (minimizes idle RAM usage on a 16 GB host and avoids WSL2 NTFS bind-mount overhead for large GGUF files).
- **Optional later:** Docker Compose with explicit external bind-mounts for `models/` and `data/`. Never bake model weights or `.env` files into Docker images.

## CPU Runtime Candidate (Mode B)
- Install/build `llama.cpp` CPU binary (`llama-server` / `llama-cli`) compiled with AVX2 (standard x86_64 Windows release builds qualify).
- Do not enable CUDA or assume GPU offloading.
