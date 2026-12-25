import type {
  ApiKeyRecord,
  AuditEvent,
  ConnectionSettings,
  DeviceRecord,
  ModeRecommendation,
  ModelRecord,
  ProjectRecord,
  ServerStatus,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function fmtBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes)) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let val = bytes;
  let i = 0;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i++;
  }
  return i === 0 ? `${Math.round(val)} B` : `${val.toFixed(2)} ${units[i]}`;
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

export function createApiClient(settings: ConnectionSettings) {
  const base = settings.serverUrl.replace(/\/+$/, "");

  async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
    if (!base) {
      throw new ApiError(0, "not_configured", "Server URL is not configured in Settings.");
    }
    const headers: Record<string, string> = {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(settings.apiKey ? { Authorization: `Bearer ${settings.apiKey}` } : {}),
      ...((init.headers as Record<string, string>) || {}),
    };
    const resp = await fetch(`${base}${path}`, { ...init, headers });
    if (!resp.ok) {
      let code = `http_${resp.status}`;
      let message = resp.statusText || `HTTP ${resp.status}`;
      try {
        const j = await resp.json();
        const err = j?.error ?? j?.detail?.error;
        if (err) {
          code = err.code || code;
          message = err.message || message;
        }
      } catch {
        // non-JSON response
      }
      throw new ApiError(resp.status, code, message);
    }
    return (await resp.json()) as T;
  }

  return {
    health: () => req<{ status: string; version: string; timestamp: string }>("/api/v1/health"),
    status: () => req<ServerStatus>("/api/v1/status"),
    listModels: (params: { search?: string; format?: string; mode?: string } = {}) => {
      const qs = new URLSearchParams();
      if (params.search) qs.set("search", params.search);
      if (params.format) qs.set("format", params.format);
      if (params.mode) qs.set("mode", params.mode);
      const s = qs.toString();
      return req<{ items: ModelRecord[]; total: number }>(`/api/v1/models${s ? `?${s}` : ""}`);
    },
    registerModel: (payload: Record<string, unknown>) =>
      req<ModelRecord>("/api/v1/models", { method: "POST", body: JSON.stringify(payload) }),
    verifyModel: (id: string) =>
      req<{ model_id: string; verified_at: string; versions: { version_tag: string; status: string }[] }>(
        `/api/v1/models/${encodeURIComponent(id)}/verify`,
        { method: "POST" },
      ),
    deleteModel: (id: string, deleteFiles: boolean, confirm: boolean) =>
      req(`/api/v1/models/${encodeURIComponent(id)}`, {
        method: "DELETE",
        body: JSON.stringify({ delete_files: deleteFiles, confirm }),
      }),
    recommendModes: (payload: Record<string, unknown>) =>
      req<ModeRecommendation>("/api/v1/inference/modes", { method: "POST", body: JSON.stringify(payload) }),
    loadRemote: (modelId: string, contextSize = 2048) =>
      req("/api/v1/inference/load", {
        method: "POST",
        body: JSON.stringify({ model_id: modelId, context_size: contextSize }),
      }),
    unloadRemote: () => req("/api/v1/inference/unload", { method: "POST" }),
    listDevices: () => req<{ items: DeviceRecord[]; total: number }>("/api/v1/devices"),
    createDevice: (payload: { name: string; platform: string; arch: string; memory_bytes?: number }) =>
      req<DeviceRecord>("/api/v1/devices", { method: "POST", body: JSON.stringify(payload) }),
    revokeDevice: (id: string) => req<DeviceRecord>(`/api/v1/devices/${encodeURIComponent(id)}/revoke`, { method: "POST" }),
    listProjects: () => req<{ items: ProjectRecord[]; total: number }>("/api/v1/projects"),
    createProject: (payload: { name: string; description: string }) =>
      req<ProjectRecord>("/api/v1/projects", { method: "POST", body: JSON.stringify(payload) }),
    listKeys: () => req<{ items: ApiKeyRecord[]; total: number }>("/api/v1/keys"),
    createKey: (payload: {
      name: string;
      device_id: string;
      project_id: string;
      scopes: string[];
      expires_in_days?: number;
    }) => req<ApiKeyRecord>("/api/v1/keys", { method: "POST", body: JSON.stringify(payload) }),
    rotateKey: (id: string) =>
      req<ApiKeyRecord>(`/api/v1/keys/${encodeURIComponent(id)}/rotate`, {
        method: "POST",
        body: JSON.stringify({ revoke_previous: true }),
      }),
    revokeKey: (id: string) => req<ApiKeyRecord>(`/api/v1/keys/${encodeURIComponent(id)}/revoke`, { method: "POST" }),
    listAudit: (params: { event_type?: string; outcome?: string; limit?: number } = {}) => {
      const qs = new URLSearchParams();
      if (params.event_type) qs.set("event_type", params.event_type);
      if (params.outcome) qs.set("outcome", params.outcome);
      qs.set("limit", String(params.limit ?? 100));
      return req<{ items: AuditEvent[]; total: number }>(`/api/v1/audit?${qs.toString()}`);
    },
    async streamChat(
      target: "pc-remote" | "mac-local",
      payload: Record<string, unknown>,
      signal: AbortSignal,
      onDelta: (text: string) => void,
      onTimings?: (tokPerSec: number) => void,
    ): Promise<void> {
      const url =
        target === "pc-remote"
          ? `${base}/api/v1/inference/chat`
          : `${settings.localLlamaUrl.replace(/\/+$/, "")}/v1/chat/completions`;
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (target === "pc-remote" && settings.apiKey) {
        headers.Authorization = `Bearer ${settings.apiKey}`;
      }
      const resp = await fetch(url, {
        method: "POST",
        headers,
        body: JSON.stringify({ ...payload, stream: true }),
        signal,
      });
      if (!resp.ok || !resp.body) {
        const txt = await resp.text();
        throw new ApiError(resp.status, `http_${resp.status}`, txt || resp.statusText);
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop() || "";
        for (const frame of parts) {
          for (const line of frame.split("\n")) {
            if (!line.startsWith("data: ")) continue;
            const raw = line.slice(6).trim();
            if (raw === "[DONE]") return;
            const obj = JSON.parse(raw);
            if (obj?.error) {
              throw new ApiError(500, "stream_error", typeof obj.error === "string" ? obj.error : obj.error.message || "Stream error");
            }
            if (typeof obj?.timings?.predicted_per_second === "number" && onTimings) {
              onTimings(obj.timings.predicted_per_second);
            }
            const delta = obj?.choices?.[0]?.delta?.content;
            if (delta) onDelta(delta);
          }
        }
      }
    },
  };
}
