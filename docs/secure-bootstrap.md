# Secure Bootstrap Flow Design

> **Status:** Design proposal for review (Phase 1B-1). No permanent API keys have been generated yet, and `server/app/cli_admin.py` `bootstrap` behavior has not yet been altered.

## Current Gaps Identified in Phase 1A
1. **Plaintext key printed to stdout:** Running `modelvault-server bootstrap` prints the full JSON response including `plaintext_key` to stdout, risking capture in terminal scrollback, screenshots, or redirected files (as occurred with `e2e\boot.txt`, now revoked & deleted).
2. **No per-install pepper generated:** `deploy/windows/setup.ps1` does not write `MODELVAULT_KEY_PEPPER` into `E:\ModelVault\.env`, so `keys.py` falls back to its fixed domain label (`ModelVault-API-Key-v1`). While high-entropy 256-bit random tokens remain resistant to brute force, a per-install random pepper provides defense-in-depth if the SQLite database file alone is leaked.
3. **No single-bootstrap guard:** Running `modelvault-server bootstrap` repeatedly creates additional unrestricted full-scope admin keys with no confirmation prompt or `--allow-additional` flag.
4. **No default expiration on bootstrap keys:** `expires_at` defaults to `null` (never expires) rather than a short bootstrap window (e.g., 24 hours–7 days) intended solely to issue scoped device keys and then revoke.
5. **Certificate CN ordering:** `server/app/cli_admin.py` prepends `127.0.0.1` to `ips`, making the certificate CN `ModelVault-127.0.0.1` (SAN entries are correct: `localhost`, `127.0.0.1`, `192.168.0.108`).
6. **File ACLs on Windows:** Private TLS key (`server-key.pem`) and `.env` inherit default volume ACLs unless explicitly restricted to the service user + `Administrators` / `SYSTEM`.

## Target Hardened Bootstrap Flow (Proposed for Phase 1B-2)
1. **Per-install pepper (before first key):**
   - `setup.ps1` (or `modelvault-server init-secrets`) generates a 32-byte CSPRNG `MODELVAULT_KEY_PEPPER` only if absent, stores it in `E:\ModelVault\.env`, and never prints it to stdout.
   - Changing the pepper invalidates existing hashed keys, so it must be backed up offline separately from `modelvault.db`.
2. **Restrict Windows ACLs before storing secrets:**
   - Remove inherited `Users` / `Authenticated Users` / `Everyone` access from `E:\ModelVault\certs\server-key.pem`, `E:\ModelVault\.env`, and `E:\ModelVault\data\`.
   - Grant Full Control only to `SYSTEM`, `Administrators`, and the owning Windows account running ModelVault.
3. **Guarded one-time bootstrap command:**
   - Refuse to create a bootstrap admin key if any active `keys:manage` key already exists, unless `--allow-additional` is explicitly passed.
   - Default bootstrap key lifetime to short expiry (e.g., `--expires-days 1` or `7`), not permanent.
   - Deliver the plaintext key strictly via interactive TTY **only** (refuse when stdout is redirected unless explicitly opted in for testing), **or** copy directly into Windows Credential Manager (`keyring`) without printing to stdout.
   - Emit an audit event (`bootstrap.key_created`) containing only the key prefix, device ID, and expiry timestamp — never the plaintext secret.
4. **Immediate least-privilege split after pairing:**
   - Use the temporary bootstrap key only to register `macbook-air-m5` + project `personal`, then issue a scoped Mac key (`status:read`, `models:list`, `models:read`, `inference:run`) and save it directly into **macOS Keychain** via `modelvault server connect`.
   - Rotate or revoke the bootstrap key once daily admin operations no longer need it.
5. **Certificate CN clarity:**
   - Pass the primary LAN IP first when generating certs so `CN` reflects `ModelVault-<LAN_IP>` while keeping `DNS:localhost`, `IP:127.0.0.1`, and `IP:<LAN_IP>` in `SAN`.

## Rules That Remain Mandatory
- Never redirect `bootstrap` output to a file (`boot.txt`, logs, etc.).
- Never commit `.env`, `server-key.pem`, `modelvault.db`, or plaintext tokens to Git.
- Never transmit production keys over plaintext HTTP.
