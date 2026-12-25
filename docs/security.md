# Security Model

> **Status:** Design baseline (implementation scheduled for Phase 2–3 and hardening in Phase 6).

## Threat Model (Personal Home LAN)
ModelVault protects against:
- Unauthorized devices on the home LAN reading model weights or consuming PC inference resources.
- Stolen or leaked device/project credentials persisting without revocation.
- Path traversal or arbitrary file reads via model-file streaming endpoints.
- Accidental leakage of secrets, API keys, or model weights into Git history.
- Corrupted or tampered model bytes transferred over the network.

Out of scope for Phase 0–5:
- Direct public internet exposure (explicitly disallowed; see [ADR-0006](adr/0006-lan-first-networking-and-vpn-deferral.md)).
- Multi-tenant hostile isolation on the same OS account.

## Mandatory Controls

### 1. API Key Lifecycle & Storage
- Separate keys per `(device, project)`.
- Cryptographically random generation via `secrets.token_urlsafe(32)`.
- Store only cryptographic hashes (HMAC-SHA-256 keyed by optional `MODELVAULT_KEY_PEPPER`, or SHA-256 for high-entropy random tokens) alongside a non-secret lookup prefix.
- Constant-time comparison (`hmac.compare_digest`) for verification.
- Show plaintext key **exactly once** at creation/rotation.
- Immediate revocation and traceable rotation (`rotated_from_id`).
- Never log `Authorization` headers or raw tokens.

### 2. Authorization & Least Privilege
- Every protected endpoint enforces explicit permission scopes (e.g., a Mac inference-only key should receive `models:list`, `models:read`, `inference:run`, `status:read`, **not** `keys:manage` or `models:manage`).

### 3. Safe File Serving (Path Traversal Prevention)
- Resolve `Path(storage_dir, relative_path).resolve()` and strictly verify it remains a child of `Path(storage_dir).resolve()`.
- Reject absolute paths, `..` components, null bytes, and symlinks escaping the managed storage root.
- Serve model bytes only by opaque database `file_id`, never raw filesystem paths in query parameters.

### 4. Integrity Verification
- Record SHA-256 hash of every registered model file.
- Include `X-ModelVault-SHA256` and `ETag` on file responses; verify incrementally on the Mac during transfer.

### 5. Audit Logging
Record append-only audit events for:
- Auth failures (missing/invalid/revoked/expired key, insufficient scope)
- Key create, rotate, revoke
- Device registration and project creation
- Model registration and integrity verification
- Model-data stream starts/completions
- Mode B load, unload, and inference requests

### 6. Repository Hygiene
- Comprehensive `.gitignore` blocks `.env*` (except `.env.example`), keys/certs, model weights, SQLite files, virtualenvs, and local configs.
- `.env.example` contains only obvious placeholder strings.

### 7. Transport Security Notes
- **Never send real production API keys over plaintext HTTP.**
- During the LAN Phase 1 PoC, use either **HTTPS with a locally trusted development certificate** (e.g., `mkcert` or local CA) or **isolated, temporary, throwaway test credentials** that are discarded after the experiment.
- Before daily persistent use (Phase 6) or any access outside a trusted LAN, enforce TLS (local CA or reverse proxy) and/or wrap traffic inside a WireGuard VPN tunnel.
- **Security boundary:** The ModelVault server binds strictly to the trusted home LAN interface (Private firewall profile only) and must **never** be port-forwarded or exposed directly to the public internet.
