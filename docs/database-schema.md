# Database Schema Design (SQLite — Draft)

> **Status:** Implemented in `server/migrations/0001_initial.sql` (SQLite WAL mode, foreign keys enforced).

## Principles
- **Engine:** SQLite 3 with `PRAGMA foreign_keys = ON;` and `PRAGMA journal_mode = WAL;`.
- **No weight blobs:** Model weights live strictly in `MODELVAULT_STORAGE_DIR` on disk.
- **No plaintext secrets:** `api_keys` stores only key prefix and cryptographic hash.
- **Timestamps:** ISO-8601 UTC text (`YYYY-MM-DDTHH:MM:SSZ`).
- **IDs:** Server-generated opaque IDs (UUIDv7/UUIDv4 strings).

## Entity Relationship Diagram

```mermaid
erDiagram
    MODELS ||--o{ MODEL_VERSIONS : has
    MODEL_VERSIONS ||--|{ MODEL_FILES : contains
    MODEL_VERSIONS ||--o{ MODEL_COMPATIBILITY : declares
    DEVICES ||--o{ API_KEYS : owns
    PROJECTS ||--o{ API_KEYS : scopes
    API_KEYS ||--o{ AUDIT_EVENTS : triggers
    DEVICES ||--o{ AUDIT_EVENTS : originates

    MODELS {
        text id PK
        text slug UK
        text display_name
        text source_provider
        text source_ref
        text license
        text description
        text created_at
        text updated_at
    }

    MODEL_VERSIONS {
        text id PK
        text model_id FK
        text version_tag
        text format
        text quantization
        text architecture
        integer parameter_count
        integer context_length
        integer total_size_bytes
        text status
        text created_at
    }

    MODEL_FILES {
        text id PK
        text version_id FK
        text relative_path UK
        text role
        integer size_bytes
        text sha256
        text verified_at
    }

    MODEL_COMPATIBILITY {
        text id PK
        text version_id FK
        text target_mode
        text runtime
        integer is_supported
        integer min_ram_bytes
        text notes
        text tested_at
    }

    DEVICES {
        text id PK
        text name UK
        text platform
        text arch
        integer memory_bytes
        text status
        text last_seen_at
        text created_at
    }

    PROJECTS {
        text id PK
        text name UK
        text description
        text created_at
    }

    API_KEYS {
        text id PK
        text prefix UK
        text key_hash
        text hash_algorithm
        text device_id FK
        text project_id FK
        text scopes_json
        text status
        text created_at
        text expires_at
        text revoked_at
        text last_used_at
        text rotated_from_id FK
    }

    AUDIT_EVENTS {
        text id PK
        text event_type
        text outcome
        text api_key_id FK
        text device_id FK
        text project_id FK
        text resource_type
        text resource_id
        text client_ip
        text details_json
        text created_at
    }
```

## Key Integrity Notes
- `MODEL_FILES.relative_path` is strictly relative to `MODELVAULT_STORAGE_DIR`; absolute paths and `..` segments are rejected at validation time.
- `MODEL_COMPATIBILITY` records explicit per-`(target_mode, runtime)` support (`mac-local` vs `pc-remote`) along with `tested_at` so verified facts remain distinguishable from inferred defaults.
- `API_KEYS.key_hash` stores a cryptographic digest (e.g., HMAC-SHA-256 with server pepper); `prefix` enables O(1) lookup without exposing secret entropy.
- `AUDIT_EVENTS.details_json` must never contain API keys, bearer headers, or raw prompt payloads by default.

## Recommended Indexes
- `idx_model_versions_model_id` on `model_versions(model_id)`
- `idx_model_files_version_id` on `model_files(version_id)`
- `idx_model_compat_version_mode` on `model_compatibility(version_id, target_mode)`
- `idx_api_keys_device_project` on `api_keys(device_id, project_id)`
- `idx_api_keys_prefix` (unique) on `api_keys(prefix)`
- `idx_audit_events_created_at` on `audit_events(created_at)`
- `idx_audit_events_event_type` on `audit_events(event_type)`
