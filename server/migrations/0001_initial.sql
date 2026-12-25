-- ModelVault initial schema (SQLite, WAL mode, foreign keys enforced)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS models (
    id              TEXT PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL,
    source_provider TEXT NOT NULL DEFAULT 'local',
    source_ref      TEXT NOT NULL DEFAULT '',
    license         TEXT NOT NULL DEFAULT '',
    description     TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_versions (
    id               TEXT PRIMARY KEY,
    model_id         TEXT NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    version_tag      TEXT NOT NULL,
    format           TEXT NOT NULL CHECK (format IN ('gguf', 'safetensors', 'mlx', 'other')),
    quantization     TEXT NOT NULL DEFAULT '',
    architecture     TEXT NOT NULL DEFAULT '',
    parameter_count  INTEGER,
    context_length   INTEGER,
    total_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (total_size_bytes >= 0),
    status           TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('ready', 'missing', 'corrupted', 'pending')),
    metadata_json    TEXT NOT NULL DEFAULT '{}',
    created_at       TEXT NOT NULL,
    UNIQUE(model_id, version_tag)
);

CREATE TABLE IF NOT EXISTS model_files (
    id            TEXT PRIMARY KEY,
    version_id    TEXT NOT NULL REFERENCES model_versions(id) ON DELETE CASCADE,
    relative_path TEXT NOT NULL UNIQUE,
    role          TEXT NOT NULL DEFAULT 'weights' CHECK (role IN ('weights', 'config', 'tokenizer', 'adapter', 'other')),
    size_bytes    INTEGER NOT NULL CHECK (size_bytes >= 0),
    sha256        TEXT NOT NULL,
    verified_at   TEXT
);

CREATE TABLE IF NOT EXISTS model_compatibility (
    id            TEXT PRIMARY KEY,
    version_id    TEXT NOT NULL REFERENCES model_versions(id) ON DELETE CASCADE,
    target_mode   TEXT NOT NULL CHECK (target_mode IN ('mac-local', 'pc-remote')),
    runtime       TEXT NOT NULL,
    is_supported  INTEGER NOT NULL CHECK (is_supported IN (0, 1)),
    min_ram_bytes INTEGER,
    notes         TEXT NOT NULL DEFAULT '',
    tested_at     TEXT,
    UNIQUE(version_id, target_mode, runtime)
);

CREATE TABLE IF NOT EXISTS devices (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    platform     TEXT NOT NULL,
    arch         TEXT NOT NULL DEFAULT '',
    memory_bytes INTEGER,
    status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
    metadata_json TEXT NOT NULL DEFAULT '{}',
    last_seen_at TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL DEFAULT '',
    prefix          TEXT NOT NULL UNIQUE,
    key_hash        TEXT NOT NULL,
    hash_algorithm  TEXT NOT NULL DEFAULT 'hmac-sha256',
    device_id       TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scopes_json     TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked', 'expired')),
    created_at      TEXT NOT NULL,
    expires_at      TEXT,
    revoked_at      TEXT,
    last_used_at    TEXT,
    rotated_from_id TEXT REFERENCES api_keys(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id            TEXT PRIMARY KEY,
    event_type    TEXT NOT NULL,
    outcome       TEXT NOT NULL CHECK (outcome IN ('success', 'failure', 'denied')),
    api_key_id    TEXT REFERENCES api_keys(id) ON DELETE SET NULL,
    device_id     TEXT REFERENCES devices(id) ON DELETE SET NULL,
    project_id    TEXT REFERENCES projects(id) ON DELETE SET NULL,
    resource_type TEXT NOT NULL DEFAULT '',
    resource_id   TEXT NOT NULL DEFAULT '',
    client_ip     TEXT NOT NULL DEFAULT '',
    details_json  TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inference_sessions (
    id            TEXT PRIMARY KEY,
    model_id      TEXT REFERENCES models(id) ON DELETE SET NULL,
    version_id    TEXT REFERENCES model_versions(id) ON DELETE SET NULL,
    target_mode   TEXT NOT NULL CHECK (target_mode IN ('mac-local', 'pc-remote')),
    runtime       TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('loading', 'ready', 'unloaded', 'error')),
    started_at    TEXT NOT NULL,
    ended_at      TEXT,
    stats_json    TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_model_versions_model_id ON model_versions(model_id);
CREATE INDEX IF NOT EXISTS idx_model_files_version_id ON model_files(version_id);
CREATE INDEX IF NOT EXISTS idx_model_compat_version_mode ON model_compatibility(version_id, target_mode);
CREATE INDEX IF NOT EXISTS idx_api_keys_device_project ON api_keys(device_id, project_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_prefix ON api_keys(prefix);
CREATE INDEX IF NOT EXISTS idx_audit_events_created_at ON audit_events(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_event_type ON audit_events(event_type);
CREATE INDEX IF NOT EXISTS idx_inference_sessions_started_at ON inference_sessions(started_at DESC);
