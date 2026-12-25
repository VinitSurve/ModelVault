# ADR-0003: API Key Authentication & Audit Model

- **Status:** Accepted
- **Date:** 2026-12-25

## Context
Both Mode A (model-data access) and Mode B (remote inference) expose powerful resources on the Windows PC. Security is a mandatory core requirement from the beginning, not a future add-on.

## Decision
1. **Scoped API Keys**: Separate API keys per `(device, project)` pair.
2. **Secure Generation**: Cryptographically random secrets (e.g., `secrets.token_urlsafe(32)`) prefixed for easy identification (e.g., `mv_live_<prefix>_<secret>`).
3. **Hashed Storage Only**: Only cryptographic hashes (e.g., HMAC-SHA-256 with optional server pepper, or Argon2id/SHA-256 of high-entropy tokens — high-entropy random tokens use fast constant-time SHA-256/HMAC-SHA-256 lookup by prefix + `hmac.compare_digest` verification) are stored in SQLite. Plaintext keys are never logged or stored.
4. **Show-Once UX**: Plaintext key is returned exactly once upon creation or rotation.
5. **Lifecycle**: Support explicit revocation and rotation (with optional overlap window or immediate revocation).
6. **Authorization**: Explicit permission scopes (`models:list`, `models:read`, `models:manage`, `inference:run`, `keys:manage`, `audit:read`, `status:read`).
7. **Audit Logging**: Record append-only audit events for authentication successes/failures (never logging raw keys), key creation/revocation/rotation, device registration, model-data downloads, and inference invocations.
8. **Transport**: Bearer token (`Authorization: Bearer <key>`).

## Consequences
- Every request to `/api/v1/*` (except minimal `/api/v1/health` liveness info without sensitive metadata) requires a valid, unrevoked key with the appropriate permission.
- Losing a plaintext key requires rotation/regeneration; recovery is impossible by design.
- API keys authenticate access; they do **not** eliminate transferring model weights for Mode A.
