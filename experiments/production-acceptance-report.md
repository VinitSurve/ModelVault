# ModelVault v0.2.0 — Final Production Acceptance Report

**Date:** 2026-12-26  
**Branch:** `develop` (`main` at `b2fec06`)  
**Repository:** https://github.com/VinitSurve/ModelVault

All live production acceptance tests completed on both real machines with **zero plaintext API keys, peppers, or TLS private keys** printed, logged, or committed. `HomeVault` (`PIDs 7180, 13556`), `E:\modelvault\exp1`, `E:\modelvault\e2e`, and pre-existing `python.exe` firewall rules remained untouched.

---

## 1. Deployed Environment

| Component | Location / Version | Verified Status |
|---|---|---|
| **Windows Server** | `E:\ModelVault` (`https://192.168.0.108:8443`, PID `15052`), Windows 10 Pro `19045`, i5-8400 (`6C/6T`), `15.88 GiB` RAM (`10.88 GiB` free idle), `308.90 GiB` free on `E:\` | **Online & healthy** (`v0.2.0`, `tls_enabled: true`, SQLite `ok`) |
| **Windows Firewall** | `ModelVault HTTPS LAN` (`{44977830-0d50-4ad8-8d42-5f3b2d9827c2}`): Inbound `Allow`, `TCP`, `LocalPort 8443`, `Profile Private` | **Active** (4 existing `python.exe` rules untouched) |
| **Windows Runtime** | `E:\modelvault\exp1\bin\llama-server.exe` (`1.2.0-dev` b13710, CPU only, `--cors-origins localhost`) | **Verified** (`gpu_accelerated: false`) |
| **Windows Storage** | `E:\modelvault\models\qwen\qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` B, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`) | **Verified** (`exp1` copy intact) |
| **Windows Dashboard** | `E:\modelvault\repo\dashboard\dist` served by FastAPI over HTTPS (`200`, SPA fallback `/studio`) | **All 8 sections accepted live** |
| **Mac Client** | Apple M5 (`arm64`), 16 GB unified memory, macOS `27.2.1`, `~/.config/modelvault/config.json` (zero secrets) | **Paired** (`mv_live_1f2d729c` in macOS Keychain `modelvault-cli`) |
| **Mac Runtime** | `experiments/.local/bin/llama-b13710/llama-server`, `MTL0: Apple M5 (12124 MiB, 12123 MiB free)` | **Verified live** |
| **TLS Certificate** | `E:\modelvault\certs\server-cert.pem` (pinned to `~/.config/modelvault/server-cert.pem`), DER SHA-256 `625c13eb7c2a8aa85caa96cb313fc6a0bb01055d93f11cb0a25d1aa3344d6dcd`, valid `2026-12-25` → `2027-12-25`, SAN `DNS=localhost, IP=127.0.0.1, IP=192.168.0.108` | **Verified** (untrusted default TLS rejected) |

---

## 2. Live Inference Acceptance (Both Modes + Hybrid)

### Mode A — Mac M5 Metal (`mac-local`, Live Keychain Run on 2026-12-26)
- **Credentials & Guard:** Paired macOS Keychain key (`mv_live_1f2d729c`), pinned TLS, full `2.00 GiB` OS reserve & `2.4×` multiplier (`--ctx 1024`: `3.43 GiB` free vs `3.41 GiB` required).
- **Transfer:** 4 parallel `206 Partial Content` HTTPS Range streams verified on both client and Windows server console — **`491.4 / 491.4 MB` at `9.69 MiB/s`** (`~53 s` incl. SHA-256 verification).
- **RAM-Disk Ownership:** `/Volumes/MV_RAMDISK_7532CD4B/.modelvault_ramdisk_owner` (`107` B) + `qwen2.5-0.5b-instruct.gguf` (`491,400,032` B).
- **Loopback CORS Args Verified Live:** `--host 127.0.0.1 --port 18091 --cors-origins http://127.0.0.1:5173,http://localhost:5173,https://192.168.0.108:8443 -c 1024 -ngl 99`.
- **Load & Memory:** **`0.878 s`** load on `MTL0: Apple M5`, RSS **`603.44 MiB`**.
- **Swap Telemetry (Honest):** `vm.swapusage` moved from `1936.69 MiB` → `4950.94 MiB` (load) → `5068.69 MiB` (post-unload). ModelVault never intentionally persists weights to SSD, but macOS may swap under memory pressure.
- **Inference:**
  - Water prompt (`--max-tokens 96 --temperature 0.1`): `TTFT 0.088 s`, `total 0.726 s`, **`108.2 tok/s`** *(under concurrent IDE/Brave/Chrome load; idle Phase 1/E2E baseline was `211.5–229 tok/s`)*.
  - Primary colors prompt (`--max-tokens 32 --temperature 0.0`): `"The three primary colors of light are red, green, and blue."` — `TTFT 0.753 s`, `total 0.875 s`, **`126.1 tok/s`**.
- **Cleanup:** Clean detach `{'unloaded': True, 'detached_device': '/dev/disk4', 'detach_status': 'detached', 'manual_recovery_required': False}`; `/Volumes` shows only `Macintosh HD` & `Recovery`; **`0`** `.gguf` files in repo, `~/.config/modelvault`, `~/.cache`, or `/tmp`.

### Mode B — Windows CPU Remote (`pc-remote`, Live Production Run on 2026-12-26)
- **Load:** **`1.284 s`** (`PC RAM free`: `10.89 GiB` → `10.39 GiB`, ~`0.50 GiB` delta).
- **Inference:**
  - Water prompt: `TTFT 0.517 s`, `total 1.481 s`, **`50.9 tok/s`**.
  - Primary colors prompt: `"The three primary colors of light are red, green, and blue."` — `TTFT 0.462 s`, `total 0.744 s`, **`44.2 tok/s`**.
- **Unload:** Returned cleanly to `idle` (`PC RAM free: 10.88 GiB`).

### Hybrid Routing (`auto`, `mac-local`, `pc-remote`)
- At `3.42 GiB` Mac free: `--preference auto` → **`pc-remote`** (`3.47 GiB > 3.42 GiB` for default `ctx=2048`).
- At `3.13 GiB` Mac free: `--preference mac-local` → **`null`** (never picks unavailable mode).
- At `4.04 GiB` Mac free: `--preference auto` → **`mac-local`** (`available: true`); manual `pc-remote` → `pc-remote`; manual `mac-local` → `mac-local`.
- **Offline & Restart Recovery (verified 2026-12-25 & 2026-12-26):** Stopped server → Mac `status` reports `offline` (`~3 s` timeout), `models list` exits `1` → restarted server → immediate recovery to `online` (`modelvault doctor` `6/6 PASS`).

---

## 3. Live Dashboard Acceptance (All 8 Sections in Windows Chrome)

Tested against `https://192.168.0.108:8443` using a temporary 1-day admin key pasted into the masked password field (clipboard immediately cleared; zero plaintext exposed in screenshots):

| Section | Verified Live Behavior |
|---|---|
| **Settings** | Masked password input, **Test & Connect** → `Connected to DESKTOP-T10IA5E`, sidebar flipped to `Windows PC Online (v0.2.0 · TLS)` |
| **Overview** | Live telemetry: `Online`, `Models / Versions: 1 / 1`, `10.43 GiB` RAM free, `308.90 GiB` storage free, `idle`, DB integrity `ok`, real `Recent Activity` |
| **Model Library** | Lists `Qwen 2.5 0.5B Instruct` (`GGUF Q4_K_M`, `468.64 MiB`, `ready`); **Inspect** modal shows GGUF metadata, SHA-256 & compatibility; **Verify** returns `v1=ready` |
| **Inference Studio** | Auto-mode banner accurate (`Mac telemetry unavailable` in browser); **Load on PC** → streamed `"Hello, how can I assist you today?"` (`TTFT 0.573s`, `Total 0.74s`, **`54.3 tok/s`**) → **Unload PC** |
| **Devices** | Created `dash-test-dev` (`macos / arm64`, `16.00 GiB`), revoked via UI → status flipped to `revoked` |
| **Projects** | Created `dash-test-proj`, listed in table (`Projects (2)`) |
| **API Keys** | Prefixes only (no plaintext shown); revoked `mv_live_e933488a` via UI → status flipped to `revoked` |
| **Activity / Audit** | Real audit rows populated; filter `key.` isolated the `key.*` rows |

**Silent API Key Lifecycle Verified via HTTPS:** `create` (`201`) → `status` (`200`) / `models` (`403`, `auth.forbidden`) → `rotate` (`200`, old key `401`, new key `200` on `status` and `403` on `models`) → `revoke` (`200`, `401` on `status`). Temp dashboard key revoked; final active key count verified back at **`2`** (`windows-admin` + `mac-m5-cli`).

---

## 4. Security & Hygiene Summary

- Windows ACLs restricted (no `Authenticated Users` / `BUILTIN\Users`) on `.env`, `certs\server-key.pem`, `certs`, `data`, `data\modelvault.db`, and `models`; ACL backups in `E:\modelvault\backups\`.
- Old `E:\modelvault\e2e\boot.txt` revoked, zero-wiped, and deleted.
- CSPRNG `MODELVAULT_KEY_PEPPER` generated silently; Windows admin key in Credential Manager; Mac scoped key in macOS Keychain.
- Online SQLite backup (`deploy/windows/backup.ps1`) verified (`PRAGMA integrity_check`: `ok`).
- `401` (missing/invalid/revoked), `403` (least-privilege), `404` (path traversal), `206`/`416` (HTTP Range), and `0` audit/repo secret leaks verified.
- Note: `POST /api/v1/keys/{id}/rotate` returned `422` when called without a JSON body during acceptance — fixed to accept an optional body alongside two dashboard polish fixes (`banner-ok` on model verify/register/remove, Audit `Details` cell wrapping).

---

## 5. Remaining Optional Notes

1. **Browser TLS trust (optional):** Import public `~/.config/modelvault/server-cert.pem` into macOS System Keychain ("Always Trust") to skip the self-signed warning in Chrome.
2. **Pre-existing broad `python.exe` firewall rules (4):** Left untouched intentionally until confirmed unused by other local Python apps; `ModelVault HTTPS LAN` (`TCP 8443`, Private) is now in place.
3. **Certificate CN cosmetic note:** Existing valid 1-year cert has `CN=ModelVault-127.0.0.1` (exact SANs cover `192.168.0.108`, `127.0.0.1`, `localhost`). Newly generated certs set `CN=ModelVault-<LAN_IP>`.
4. **Release PR:** Ready to merge `develop` → `main` (`b2fec06` is the only `main`-only commit, from PR #1).
