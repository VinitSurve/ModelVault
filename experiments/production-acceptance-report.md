# ModelVault v0.2.0 — Production Acceptance & Hardening Report

**Date:** 2026-12-25  
**Branch:** `develop` (server & Mac running `232257a`; `main` remains at `b2fec06`)  
**Repository:** https://github.com/VinitSurve/ModelVault

No secrets, API keys, peppers, or TLS private keys were printed, logged, or committed during acceptance testing. `HomeVault` (`PIDs 9436, 13640`), `E:\modelvault\exp1`, and `E:\modelvault\e2e` remained completely untouched.

---

## 1. Deployed Environment

| Component | Location / Version | Verified Status |
|---|---|---|
| **Windows Server** | `E:\ModelVault` (`https://192.168.0.108:8443`, PID `12132`), Windows 10 Pro `19045`, i5-8400 (`6C/6T`), `15.88 GiB` RAM, `309.10 GiB` free on `E:\` | **Online & healthy** (`v0.2.0`, `tls_enabled: true`, SQLite `ok`) |
| **Windows Runtime** | `E:\modelvault\exp1\bin\llama-server.exe` (`1.2.0-dev` b13710, CPU only, `--cors-origins localhost`) | **Verified** (`gpu_accelerated: false`) |
| **Windows Storage** | `E:\modelvault\models\qwen\qwen2.5-0.5b-instruct-q4_k_m.gguf` (`491,400,032` B, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`) | **Verified** (`exp1` copy intact) |
| **Windows Dashboard** | `E:\modelvault\repo\dashboard\dist` served by FastAPI (`index.html`, `index-IBQrkM3h.js`, `index-B_3hbkEb.css`, SPA fallback `/studio`) | **HTTP 200 over TLS** |
| **Mac Client** | Apple M5 (`arm64`), 16 GB unified memory, macOS `27.2.1`, `~/.config/modelvault/config.json` (zero secrets) | **Paired** (`mv_live_1f2d729c` in macOS Keychain `modelvault-cli`) |
| **Mac Runtime** | `experiments/.local/bin/llama-b13710/llama-server`, `MTL0: Apple M5 (12124 MiB, 12123 MiB free)` | **Detected & ready** |
| **TLS Certificate** | `E:\modelvault\certs\server-cert.pem` (pinned to `~/.config/modelvault/server-cert.pem`), DER SHA-256 `625c13eb7c2a8aa85caa96cb313fc6a0bb01055d93f11cb0a25d1aa3344d6dcd`, valid `2026-12-25` → `2027-12-25`, SAN `DNS=localhost, IP=127.0.0.1, IP=192.168.0.108` | **Verified** (untrusted default TLS rejected) |

---

## 2. Security Hardening & Verification

| Check | Result |
|---|---|
| Old bootstrap file `E:\modelvault\e2e\boot.txt` | Key `mv_live_512f66c0` revoked (`key.revoked` audited), zero-wiped (1,514 B), deleted |
| Windows ACL backups | Saved under `E:\modelvault\backups\` (`acl-env.txt`, `acl-certs.txt`, `acl-data.txt`, `acl-models.txt`, `env.bak`) |
| Windows ACL restriction | Inheritance removed on `.env`, `certs\server-key.pem`, `certs`, `data`, `data\modelvault.db`, `models`; granted ONLY `SYSTEM`, `BUILTIN\Administrators`, `DESKTOP-T10IA5E\Admin` |
| `MODELVAULT_KEY_PEPPER` | Generated silently via `modelvault-server init-pepper` (32-byte CSPRNG, never printed) |
| Windows admin key bootstrap | `windows-admin` (`mv_live_d26fa1f2`, 30-day expiry) stored directly in Windows Credential Manager (`modelvault-server-admin`) via `--store-keyring`; zero plaintext printed |
| Mac pairing | One-shot TLS-pinned `deploy/windows/pair_handoff.py` (`ae8f420`) → `modelvault server connect --api-key-stdin` → macOS Keychain (`mv_live_1f2d729c`, least-privilege scopes: `status:read`, `models:list`, `models:read`, `inference:run`) |
| Unauthenticated API access | `401` on `/status`, `/models`, `/keys`, `/devices`, `/audit` |
| Invalid Bearer key | `401` |
| Untrusted default TLS | Rejected (`URLError`) |
| Least-privilege `403` enforcement | Mac key denied (`403`) on `GET /keys`, `GET /devices`, `GET /audit`, `POST /models` |
| Path traversal guard | `GET /api/v1/models/.../files/..%2f..%2f.env` → `404` |
| HTTP Range guards | `HEAD` → `200` (`Accept-Ranges: bytes`); `bytes=0-63` → `206` (`GGUF`); `bytes=999999999-` → `416` |
| `audit_events` hygiene | `17` rows inspected; `0` secret/bearer leaks |
| Repo hygiene | `126` tracked files; `0` forbidden files/extensions/secrets |
| Mac disk hygiene | `0` `.gguf` files in repo, `~/.config/modelvault`, `~/.cache`, `/tmp`; `/Volumes` contains only `Macintosh HD`, `Recovery` |

---

## 3. Live Functional Acceptance Results

### `modelvault doctor`
- **6/6 PASS:** Config file exists, API key configured securely (OS Keychain), local `llama-server` binary, Metal GPU (`MTL0: Apple M5`), Windows server reachable, API authentication valid (`status:read OK`).

### Model Registry
- Registered `qwen2.5-0.5b-instruct` (`v1`, GGUF v3, `291` tensors, `architecture=qwen2`, `quantization=Q4_K_M`, `context_length=32768`, `491,400,032` B, SHA-256 verified, `status=ready`).

### Mode B — Windows CPU Remote Inference (Live Production Run)
- **Load:** `0.876 s` (`PC RAM free`: `10.60 GiB` → `10.11 GiB`, ~`0.49 GiB` delta).
- **Prompt:** `"Explain why water is essential for life in two short sentences."` (`--max-tokens 96 --temperature 0.1`)
- **Output:** `"Water is essential for life because it serves as a solvent, allowing cells to transport nutrients, ions, and waste products throughout the body, while also acting as a medium for cellular processes such as metabolism and cellular respiration."`
- **Metrics:** `TTFT 1.323 s`, `total 2.204 s`, **`50.4 tok/s`**
- **Unload:** Cleanly returned to `idle`.

### Hybrid Mode Selection & Mode A Pre-Flight (Live Bug Caught & Fixed!)
- **Observed bug:** At `3.04 GiB` available Mac RAM, `hybrid.py` previously used a `1 GiB` safety margin and recommended `mac-local`, while `mac_runtime.py` used a `2 GiB` reserve (`3.47 GiB` required) and rejected the load.
- **Fix (`232257a`):** Aligned `hybrid.py` `mac_ram_reserve_bytes` to `2 * 1024**3` (matching CLI pre-flight byte-for-byte) and added regression test `test_hybrid_mac_reserve_matches_cli_preflight`.
- **Re-verified live after restart:**
  - `--preference auto` → `recommended_mode: "pc-remote"` (`Estimated peak memory (3.47 GiB, incl. RAM-disk buffering) exceeds Mac available memory (3.10 GiB).`)
  - `--preference mac-local` → `recommended_mode: null` (never selects an unavailable mode)
- **Mode A load during this session:** Pre-flight **safely rejected** at `2.69 GiB` free vs `3.47 GiB` required (`0` bytes transferred, `0` RAM disk mounted) because user applications (`eurotrucks2`, Chrome, IDE) were consuming ~81–85% of unified memory.
- **Prior verified Mode A execution on this exact Mac/model:** See [`experiments/e2e-results.md`](e2e-results.md) (`61.11 s` 4-stream transfer + SHA-256 + RAM disk, `0.432 s` warm load, `656.61 MiB` RSS, `TTFT 0.048 s`, **`211.5 tok/s`**, clean detach). Re-run the live Keychain Mode A pass once ~1.5–2 GiB more Mac RAM is free.

### Offline Recovery & SQLite Backup
- **Backup (`deploy/windows/backup.ps1`):** Created `E:\modelvault\backups\modelvault-20261225-144321.db` (`163,840` B), `PRAGMA integrity_check`: `('ok',)`.
- **Offline test:** Stopped PID `10488`; Mac `modelvault status` reported `offline` (`timed out` in ~3 s); `modelvault models list` exited `1` cleanly.
- **Restart recovery:** Restarted Windows server on `232257a` (PID `12132`); Mac `modelvault status` recovered immediately to `online`.

---

## 4. Automated Tests & Commits (on `develop`)

| Commit | Summary |
|---|---|
| `3b694bd` | `feat(security): harden bootstrap with pepper, keyring handoff, and LAN CN` |
| `3518bb1` | `fix(security): restrict loopback llama-server CORS origins` |
| `a54c997` | `feat(cli): support --api-key-stdin for server connect` |
| `33e9ecc` | `fix(dashboard): prevent silent auto fallback and surface action errors` |
| `ae8f420` | `feat(deploy): add one-shot TLS-pinned scoped-key pairing handoff helper` |
| `232257a` | `fix(hybrid): align Mac memory reserve with CLI pre-flight (2 GiB)` |

- **Server pytest:** `33` tests (`32 passed` before `232257a` + `10/10` in `test_inference_and_hybrid.py` after `232257a`).
- **CLI pytest:** `15 passed` (including real subprocess `SIGTERM` cleanup & RAM-disk ownership verification).
- **Dashboard:** `tsc --noEmit` 0 errors, `vite v6.4.6` production build clean on both Mac and Windows.
- **GitHub Actions CI:** **GREEN** on `3518bb1`, `33e9ecc`, `ae8f420`, and `232257a`.

---

## 5. Remaining Manual / Optional Items

1. **Elevated Windows Firewall Tightening:** 4 pre-existing broad `python.exe` Private-profile Inbound rules exist (`pythoncore-3.12`/`3.15` TCP+UDP, `LocalPort: Any`). `HomeVault` (`9436`, `13640`) has zero inbound TCP listening ports, but adding a dedicated scoped rule requires elevated (Admin) PowerShell:
   ```powershell
   New-NetFirewallRule -DisplayName 'ModelVault HTTPS LAN' -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private
   ```
   Do not remove broad `python.exe` rules until you confirm no other Python app relies on them.
2. **Mac Keychain Mode A Re-Run (when ~1.5–2 GiB more Mac RAM is free):**
   ```bash
   cli/.venv/bin/modelvault inference load qwen2.5-0.5b-instruct --mode mac-local
   cli/.venv/bin/modelvault inference chat --prompt "Explain why water is essential for life in two short sentences." --mode mac-local --max-tokens 96
   cli/.venv/bin/modelvault inference unload --mode mac-local
   ```
3. **Browser TLS Trust (optional):** To open `https://192.168.0.108:8443` in Chrome without a self-signed certificate warning, import the public `~/.config/modelvault/server-cert.pem` into macOS System Keychain and set "Always Trust" for SSL.
4. **Certificate CN cosmetic note:** The live cert currently has `CN=ModelVault-127.0.0.1` (exact SANs cover `192.168.0.108`, `127.0.0.1`, `localhost`). Newly generated certs (`3b694bd`) set `CN=ModelVault-<LAN_IP>`.
5. **Merge `develop` → `main`:** Ready for PR / fast-forward merge review once desired.
