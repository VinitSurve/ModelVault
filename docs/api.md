# API Design (Draft — `/api/v1`)

> **Status:** Design draft for Phase 2–4 implementation. No endpoints are implemented yet.

## Conventions
- **Base path:** `/api/v1`
- **Authentication:** `Authorization: Bearer <api_key>` required on all endpoints except minimal liveness `GET /api/v1/health`.
- **Content type:** `application/json` for control plane, `application/octet-stream` for model file streaming, `text/event-stream` (SSE) for streamed inference responses.
- **Errors:** Consistent JSON envelope:
  ```json
  {
    "error": {
      "code": "insufficient_memory",
      "message": "Model requires ~5.4 GB RAM; Windows PC has 3.8 GB available.",
      "details": {}
    }
  }
  ```

## Permission Scopes

| Scope | Grants |
|---|---|
| `status:read` | Detailed server hardware/runtime telemetry |
| `models:list` | List/inspect model metadata and compatibility |
| `models:read` | Stream/download model weight bytes (Mode A) |
| `models:manage` | Register, update, verify, or remove model metadata |
| `inference:run` | Invoke Mode B remote inference on the Windows PC |
| `keys:manage` | Register devices, create/rotate/revoke API keys |
| `audit:read` | Read audit event log |

## Planned Endpoints

### Health & Status
| Method | Path | Scope | Description |
|---|---|---|---|
| `GET` | `/api/v1/health` | None | Minimal liveness probe (`status`, `version`, `timestamp`). No sensitive details. |
| `GET` | `/api/v1/status` | `status:read` | CPU, free/total RAM, disk headroom, loaded model, installed runtimes. |

### Models & Files
| Method | Path | Scope | Description |
|---|---|---|---|
| `GET` | `/api/v1/models` | `models:list` | Paginated list of models with format, size, compatibility flags. |
| `GET` | `/api/v1/models/{model_id}` | `models:list` | Detailed metadata, versions, file manifest, SHA-256 hashes, compatibility matrix. |
| `POST` | `/api/v1/models` | `models:manage` | Register a manually ingested model present in managed storage. |
| `POST` | `/api/v1/models/{model_id}/verify` | `models:manage` | Re-compute and verify SHA-256 hashes against stored records. |
| `GET` | `/api/v1/models/{model_id}/files/{file_id}` | `models:read` | Authenticated streaming access with `Accept-Ranges: bytes`, HTTP `206 Partial Content`, `ETag`, and `X-ModelVault-SHA256`. |
| `HEAD` | `/api/v1/models/{model_id}/files/{file_id}` | `models:read` | Inspect exact size, hash, and range support before transfer. |

### Remote Inference (Mode B — Windows PC CPU)
| Method | Path | Scope | Description |
|---|---|---|---|
| `POST` | `/api/v1/inference/load` | `inference:run` | Explicitly load a compatible model onto Windows CPU (with RAM pre-flight check). |
| `POST` | `/api/v1/inference/unload` | `inference:run` | Unload the active Windows model to free RAM. |
| `POST` | `/api/v1/inference/chat` | `inference:run` | Chat completion request; supports `stream: true` (SSE) and `stream: false`. |
| `POST` | `/api/v1/inference/completions` | `inference:run` | Prompt completion request; supports streaming SSE. |

### Devices, Projects, API Keys & Audit
| Method | Path | Scope | Description |
|---|---|---|---|
| `GET` | `/api/v1/devices` | `keys:manage` | List registered devices. |
| `POST` | `/api/v1/devices` | `keys:manage` | Register a new device. |
| `GET` | `/api/v1/projects` | `keys:manage` | List projects. |
| `POST` | `/api/v1/projects` | `keys:manage` | Create a project namespace. |
| `GET` | `/api/v1/keys` | `keys:manage` | List API key metadata (prefix, device, project, scopes, status — **never** plaintext or hash). |
| `POST` | `/api/v1/keys` | `keys:manage` | Create a scoped key. Returns plaintext key **once**. |
| `POST` | `/api/v1/keys/{key_id}/rotate` | `keys:manage` | Issue replacement key (plaintext returned **once**) and revoke/expire prior key. |
| `POST` | `/api/v1/keys/{key_id}/revoke` | `keys:manage` | Immediately revoke a key. |
| `GET` | `/api/v1/audit` | `audit:read` | Query paginated audit events. |

## Expected Error Codes
- `401 unauthorized` — Missing, malformed, unknown, expired, or revoked API key.
- `403 forbidden` — Valid key lacks required scope.
- `404 not_found` — Model, file, key, or device not found.
- `409 conflict` — Duplicate model version/path or busy runtime.
- `416 range_not_satisfiable` — Invalid HTTP `Range` header.
- `422 incompatible_model` — Model format/runtime unsupported on target mode.
- `507 insufficient_memory` — Pre-flight check rejected load due to memory budget.
- `503 runtime_unavailable` — Inference runtime not installed, crashed, or offline.
