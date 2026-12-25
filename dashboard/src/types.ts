export interface ModelFile {
  id: string;
  version_id: string;
  relative_path: string;
  role: string;
  size_bytes: number;
  sha256: string;
  verified_at: string | null;
}

export interface ModelCompat {
  target_mode: "mac-local" | "pc-remote";
  runtime: string;
  is_supported: boolean;
  min_ram_bytes: number | null;
  notes: string;
  tested_at: string | null;
}

export interface ModelVersion {
  id: string;
  version_tag: string;
  format: string;
  quantization: string;
  architecture: string;
  parameter_count: number | null;
  context_length: number | null;
  total_size_bytes: number;
  status: string;
  created_at: string;
  files: ModelFile[];
  compatibility: ModelCompat[];
}

export interface ModelRecord {
  id: string;
  slug: string;
  display_name: string;
  source_provider: string;
  source_ref: string;
  license: string;
  description: string;
  created_at: string;
  updated_at: string;
  versions: ModelVersion[];
}

export interface ServerStatus {
  status: string;
  version: string;
  timestamp: string;
  tls_enabled: boolean;
  database: { healthy: boolean; detail: string };
  counts: {
    models: number;
    versions: number;
    devices: number;
    projects: number;
    active_keys: number;
  };
  system: {
    hostname: string;
    os: string;
    os_release: string;
    arch: string;
    cpu_physical_cores: number | null;
    cpu_logical_cores: number | null;
    cpu_percent: number;
    memory: { total_bytes: number; available_bytes: number; used_bytes: number; percent: number };
    swap: { total_bytes: number; used_bytes: number; free_bytes: number; percent: number };
    storage: { path: string; total_bytes: number; used_bytes: number; free_bytes: number };
  };
  inference: {
    runtime: string;
    gpu_accelerated: boolean;
    binary_available: boolean;
    state: string;
    active_model_id: string | null;
    active_model_slug: string | null;
    context_size: number | null;
    threads: number | null;
    process_rss_bytes: number | null;
    load_duration_s: number | null;
    last_error: string;
  };
}

export interface DeviceRecord {
  id: string;
  name: string;
  platform: string;
  arch: string;
  memory_bytes: number | null;
  status: string;
  last_seen_at: string | null;
  created_at: string;
}

export interface ProjectRecord {
  id: string;
  name: string;
  description: string;
  created_at: string;
}

export interface ApiKeyRecord {
  id: string;
  name: string;
  prefix: string;
  device_id: string;
  device_name: string;
  project_id: string;
  project_name: string;
  scopes: string[];
  status: string;
  created_at: string;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  rotated_from_id: string | null;
  plaintext_key?: string;
}

export interface AuditEvent {
  id: string;
  event_type: string;
  outcome: string;
  api_key_id: string | null;
  device_id: string | null;
  project_id: string | null;
  resource_type: string;
  resource_id: string;
  client_ip: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ModeRecommendation {
  recommended_mode: "mac-local" | "pc-remote" | null;
  explanation: string;
  modes: {
    "mac-local": {
      available: boolean;
      runtime: string | null;
      estimated_memory_bytes: number;
      estimated_transfer_s: number | null;
      unavailable_reasons: string[];
    };
    "pc-remote": {
      available: boolean;
      runtime: string | null;
      estimated_memory_bytes: number;
      unavailable_reasons: string[];
    };
  };
}

export interface ConnectionSettings {
  serverUrl: string;
  apiKey: string;
  localLlamaUrl: string;
  defaultMode: "auto" | "pc-remote" | "mac-local";
}

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: "pc-remote" | "mac-local";
  modelSlug?: string;
  ttftS?: number;
  totalS?: number;
  tokPerSec?: number;
}
