# Windows PC — Phase 1 Baseline (Verified via CRD)

- **Date:** 2026-12-25 (PC clock: `12/25/2026 11:22 AM`)
- **Verification method:** Read-only PowerShell commands executed over the active Chrome Remote Desktop session.
- **Co-located service observed:** `C:\Users\Admin\Documents\HomeVault\.venv\Scripts\python.exe` running `homevault.service` (polling Google Drive every 60 s). Left completely untouched; all ModelVault experiments must remain isolated from it.

## Hardware & OS
| Property | Verified Value |
|---|---|
| **OS** | Microsoft Windows 10 Pro (`10.0.19045`, Build `19045`) |
| **System Model** | `H110M-H` (BIOS: American Megatrends Inc. `C4`, `12/3/2018`) |
| **CPU** | Intel Core `i5-8400` @ `2.80 GHz` (`6` cores, `6` logical processors, max `2808` MHz) |
| **GPU** | Intel UHD Graphics 630 (driver `26.20.100.7642`, AdapterRAM `1073741824` bytes) |
| **RAM** | `16,263 MB` total, **`11,375 MB` available** at idle |

### Storage Volumes
| Drive | Used (GB) | Free (GB) | Notes |
|---|---:|---:|---|
| `C:\` | `115.45` | `122.39` | OS / apps |
| `D:\` | `17.39` | `93.80` | Secondary volume |
| `E:\` | `166.68` | **`310.25`** | Best candidate for central model repository (`E:\ModelVault\`) |

*(Total free space across all drives: `526.44 GB`; total capacity: `~826 GB`.)*

## Network & Firewall
| Property | Verified Value |
|---|---|
| **Active NIC** | `Ethernet` — `Realtek PCIe GbE Family Controller` (`802.3`) |
| **Negotiated Link Speed** | **`100 Mbps`** *(hard ceiling ~11.5–12.5 MB/s — bottleneck!)* |
| **IPv4 Address** | `192.168.0.108/24` |
| **Connection Profile** | `Network` — **`Private`** |
| **Windows Firewall** | `Domain`: Enabled (`NotConfigured`), `Private`: Enabled (`NotConfigured`), `Public`: Enabled (`NotConfigured`) |

> **Critical network finding:** Although the NIC hardware is Gigabit (`GbE`), the negotiated link speed is **`100 Mbps`** (likely a 100 Mbps router LAN port, 4-wire/Cat5 cable, or NIC speed setting). Together with the Mac's 2.4 GHz `802.11n` 144 Mbps PHY link, LAN transfer speed cannot exceed ~11–12 MB/s until both ends move to 1 Gbps / 5 GHz Wi-Fi.

## Installed Tools
- Present on `PATH`:
  - `python.exe`: `Python 3.15.0` (WindowsApps)
  - `py.exe`: lists `3.15.0` (`*`), **`3.12.10`**, **`CPython 3.13.18` (Astral)**
  - `uv.exe`: Astral `uv` (WinGet package)
  - `git.exe`: `git version 2.55.0.windows.5`
  - `node.exe`: `E:\New folder (7)\node.exe`
  - `curl.exe`: `C:\Windows\system32\curl.exe`
- Not found on `PATH`: `docker`, `iperf3`, `ollama`, `llama-server`, `llama-cli`, `openssl`, `mkcert`.
