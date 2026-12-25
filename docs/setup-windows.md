# Windows Setup Guide (Central Server)

> **Status:** Preparation checklist for Phase 1. Windows PC has not yet been inspected directly.

## Target Machine (User-Provided)
- Intel i5-8400 (6 cores), 16 GB RAM, Intel UHD 630 (no NVIDIA GPU)
- ~800 GB storage
- Ethernet connection to home router
- Accessed remotely via Chrome Remote Desktop (for admin only)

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
D:\ModelVault\
├── models\       # MODELVAULT_STORAGE_DIR (authoritative weights; never in Git)
├── data\         # MODELVAULT_DB_PATH (SQLite database + WAL files)
└── logs\         # Rotating server logs
```
*(Adjust drive letter to match the ~800 GB volume.)*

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
