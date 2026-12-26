import React, { useState } from "react";
import { Copy, KeyRound, Plus, RefreshCw, ShieldOff } from "lucide-react";
import { ApiError, fmtBytes, fmtTime } from "../api";
import type { ApiKeyRecord, AuditEvent, DeviceRecord, ProjectRecord } from "../types";

const ALL_SCOPES = [
  "status:read",
  "models:list",
  "models:read",
  "models:manage",
  "inference:run",
  "keys:manage",
  "audit:read",
];

interface ApiClient {
  createDevice: (p: { name: string; platform: string; arch: string; memory_bytes?: number }) => Promise<DeviceRecord>;
  revokeDevice: (id: string) => Promise<DeviceRecord>;
  createProject: (p: { name: string; description: string }) => Promise<ProjectRecord>;
  createKey: (p: { name: string; device_id: string; project_id: string; scopes: string[]; expires_in_days?: number }) => Promise<ApiKeyRecord>;
  rotateKey: (id: string) => Promise<ApiKeyRecord>;
  revokeKey: (id: string) => Promise<ApiKeyRecord>;
}

export const DevicesPage: React.FC<{ devices: DeviceRecord[]; api: ApiClient; onReload: () => void }> = ({ devices, api, onReload }) => {
  const [name, setName] = useState("");
  const [platform, setPlatform] = useState("macos");
  const [arch, setArch] = useState("arm64");
  const [memGb, setMemGb] = useState("16");
  const [err, setErr] = useState("");

  async function addDevice(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      await api.createDevice({
        name: name.trim(),
        platform,
        arch,
        memory_bytes: memGb ? Math.round(Number(memGb) * 1024 ** 3) : undefined,
      });
      setName("");
      onReload();
    } catch (ex) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    }
  }

  return (
    <div className="content">
      {err && <div className="banner banner-err">{err}</div>}
      <form className="panel" onSubmit={addDevice}>
        <div className="panel-title" style={{ marginBottom: 10 }}>Register Device</div>
        <div className="toolbar">
          <input required placeholder="Device name (e.g. macbook-air-m5)" value={name} onChange={(e) => setName(e.target.value)} style={{ flex: 1, minWidth: 180 }} />
          <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
            <option value="macos">macOS</option>
            <option value="windows">Windows</option>
            <option value="linux">Linux</option>
          </select>
          <input placeholder="Arch" value={arch} onChange={(e) => setArch(e.target.value)} style={{ width: 100 }} />
          <input placeholder="RAM (GiB)" type="number" value={memGb} onChange={(e) => setMemGb(e.target.value)} style={{ width: 96 }} />
          <button type="submit" className="btn btn-primary"><Plus size={14} /> Register</button>
        </div>
      </form>

      <div className="panel">
        <div className="panel-header"><span className="panel-title">Registered Devices ({devices.length})</span></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Platform</th><th>Memory</th><th>Status</th><th>Last Seen</th><th /></tr></thead>
            <tbody>
              {devices.length === 0 && <tr><td colSpan={6} className="empty">No devices registered.</td></tr>}
              {devices.map((d) => (
                <tr key={d.id}>
                  <td><strong>{d.name}</strong><div className="mono" style={{ fontSize: 11, color: "var(--ink-dim)" }}>{d.id.slice(0, 8)}</div></td>
                  <td>{d.platform} / {d.arch || "—"}</td>
                  <td className="mono">{fmtBytes(d.memory_bytes)}</td>
                  <td><span className={`badge ${d.status === "active" ? "badge-green" : "badge-red"}`}>{d.status}</span></td>
                  <td className="mono" style={{ fontSize: 12 }}>{fmtTime(d.last_seen_at)}</td>
                  <td style={{ textAlign: "right" }}>
                    {d.status === "active" && (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={async () => {
                          setErr("");
                          try {
                            await api.revokeDevice(d.id);
                            onReload();
                          } catch (ex) {
                            setErr(ex instanceof ApiError ? ex.message : String(ex));
                          }
                        }}
                      >
                        <ShieldOff size={12} /> Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export const ProjectsPage: React.FC<{ projects: ProjectRecord[]; api: ApiClient; onReload: () => void }> = ({ projects, api, onReload }) => {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [err, setErr] = useState("");

  async function addProject(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      await api.createProject({ name: name.trim(), description: desc.trim() });
      setName("");
      setDesc("");
      onReload();
    } catch (ex) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    }
  }

  return (
    <div className="content">
      {err && <div className="banner banner-err">{err}</div>}
      <form className="panel" onSubmit={addProject}>
        <div className="panel-title" style={{ marginBottom: 10 }}>Create Project</div>
        <div className="toolbar">
          <input required placeholder="Project name" value={name} onChange={(e) => setName(e.target.value)} style={{ width: 220 }} />
          <input placeholder="Description" value={desc} onChange={(e) => setDesc(e.target.value)} style={{ flex: 1, minWidth: 200 }} />
          <button type="submit" className="btn btn-primary"><Plus size={14} /> Create</button>
        </div>
      </form>
      <div className="panel">
        <div className="panel-header"><span className="panel-title">Projects ({projects.length})</span></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Description</th><th>Created</th></tr></thead>
            <tbody>
              {projects.length === 0 && <tr><td colSpan={3} className="empty">No projects created.</td></tr>}
              {projects.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.name}</strong></td>
                  <td style={{ color: "var(--ink-muted)" }}>{p.description || "—"}</td>
                  <td className="mono" style={{ fontSize: 12 }}>{fmtTime(p.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export const KeysPage: React.FC<{
  keys: ApiKeyRecord[];
  devices: DeviceRecord[];
  projects: ProjectRecord[];
  api: ApiClient;
  onReload: () => void;
}> = ({ keys, devices, projects, api, onReload }) => {
  const activeDevices = devices.filter((d) => d.status === "active");
  const [name, setName] = useState("");
  const [deviceId, setDeviceId] = useState(activeDevices[0]?.id || "");
  const [projectId, setProjectId] = useState(projects[0]?.id || "");
  const [scopes, setScopes] = useState<string[]>(["status:read", "models:list", "models:read", "inference:run"]);
  const [expiresDays, setExpiresDays] = useState("");
  const [revealed, setRevealed] = useState<string | null>(null);
  const [err, setErr] = useState("");

  function toggleScope(s: string) {
    setScopes((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    try {
      const selectedDevice = activeDevices.some((d) => d.id === deviceId) ? deviceId : activeDevices[0]?.id || "";
      const res = await api.createKey({
        name: name.trim(),
        device_id: selectedDevice,
        project_id: projectId || projects[0]?.id || "",
        scopes,
        expires_in_days: expiresDays ? Number(expiresDays) : undefined,
      });
      setRevealed(res.plaintext_key || null);
      setName("");
      onReload();
    } catch (ex) {
      setErr(ex instanceof ApiError ? ex.message : String(ex));
    }
  }

  return (
    <div className="content">
      {err && <div className="banner banner-err">{err}</div>}
      <form className="panel" onSubmit={create}>
        <div className="panel-title" style={{ marginBottom: 10 }}>Create Scoped API Key</div>
        <div className="toolbar" style={{ marginBottom: 10 }}>
          <input placeholder="Key label" value={name} onChange={(e) => setName(e.target.value)} style={{ width: 180 }} />
          <select value={activeDevices.some((d) => d.id === deviceId) ? deviceId : activeDevices[0]?.id || ""} onChange={(e) => setDeviceId(e.target.value)}>
            {activeDevices.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          <select value={projectId || projects[0]?.id || ""} onChange={(e) => setProjectId(e.target.value)}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <input type="number" placeholder="Expires (days)" min={1} max={3650} value={expiresDays} onChange={(e) => setExpiresDays(e.target.value)} style={{ width: 130 }} />
          <button type="submit" className="btn btn-primary" disabled={scopes.length === 0 || activeDevices.length === 0 || projects.length === 0}>
            <KeyRound size={14} /> Generate Key
          </button>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
          {ALL_SCOPES.map((s) => (
            <label key={s} style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, color: "var(--ink-muted)", cursor: "pointer" }}>
              <input type="checkbox" checked={scopes.includes(s)} onChange={() => toggleScope(s)} />
              <span className="mono">{s}</span>
            </label>
          ))}
        </div>
      </form>

      <div className="panel">
        <div className="panel-header"><span className="panel-title">API Keys ({keys.length})</span></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Prefix</th><th>Device / Project</th><th>Scopes</th><th>Status</th><th>Last Used</th><th /></tr></thead>
            <tbody>
              {keys.length === 0 && <tr><td colSpan={6} className="empty">No API keys found.</td></tr>}
              {keys.map((k) => (
                <tr key={k.id}>
                  <td><code className="inline-code">{k.prefix}</code><div style={{ fontSize: 11.5, color: "var(--ink-dim)" }}>{k.name || "—"}</div></td>
                  <td style={{ whiteSpace: "nowrap" }}>{k.device_name}<div style={{ fontSize: 11.5, color: "var(--ink-dim)" }}>{k.project_name}</div></td>
                  <td><div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>{k.scopes.map((s) => <span className="badge badge-neutral mono" key={s}>{s}</span>)}</div></td>
                  <td><span className={`badge ${k.status === "active" ? "badge-green" : "badge-red"}`}>{k.status}</span></td>
                  <td className="mono" style={{ fontSize: 12, whiteSpace: "nowrap" }}>{fmtTime(k.last_used_at)}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    {k.status === "active" && (
                      <>
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ marginRight: 6 }}
                          onClick={async () => {
                            setErr("");
                            try {
                              const r = await api.rotateKey(k.id);
                              setRevealed(r.plaintext_key || null);
                              onReload();
                            } catch (ex) {
                              setErr(ex instanceof ApiError ? ex.message : String(ex));
                            }
                          }}
                        >
                          <RefreshCw size={12} /> Rotate
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={async () => {
                            setErr("");
                            try {
                              await api.revokeKey(k.id);
                              onReload();
                            } catch (ex) {
                              setErr(ex instanceof ApiError ? ex.message : String(ex));
                            }
                          }}
                        >
                          Revoke
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {revealed && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="modal-title">Save Your API Key Now</div>
            <div className="banner banner-warn">
              This plaintext key is shown only once. ModelVault stores only its cryptographic hash and cannot recover it later.
            </div>
            <div className="code-block">
              <div className="code-head">
                <span>API Key</span>
                <button type="button" className="btn btn-sm" onClick={() => navigator.clipboard.writeText(revealed)}>
                  <Copy size={12} /> Copy
                </button>
              </div>
              <pre><code>{revealed}</code></pre>
            </div>
            <div className="modal-actions">
              <button type="button" className="btn btn-primary" onClick={() => setRevealed(null)}>I have saved this key</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export const AuditPage: React.FC<{ events: AuditEvent[] }> = ({ events }) => {
  const [filter, setFilter] = useState("");
  const shown = events.filter((e) => !filter || e.event_type.includes(filter) || e.outcome.includes(filter));
  return (
    <div className="content">
      <div className="toolbar">
        <input placeholder="Filter by event type or outcome..." value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: 320 }} />
      </div>
      <div className="panel">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Timestamp</th><th>Event</th><th>Outcome</th><th>Resource</th><th>Client IP</th><th>Details</th></tr></thead>
            <tbody>
              {shown.length === 0 && <tr><td colSpan={6} className="empty">No matching audit events.</td></tr>}
              {shown.map((e) => (
                <tr key={e.id}>
                  <td className="mono" style={{ fontSize: 12, whiteSpace: "nowrap" }}>{fmtTime(e.created_at)}</td>
                  <td className="mono">{e.event_type}</td>
                  <td><span className={`badge ${e.outcome === "success" ? "badge-green" : "badge-red"}`}>{e.outcome}</span></td>
                  <td className="mono" style={{ fontSize: 12 }}>{e.resource_type} {e.resource_id ? `· ${e.resource_id.slice(0, 8)}` : ""}</td>
                  <td className="mono" style={{ fontSize: 12 }}>{e.client_ip || "—"}</td>
                  <td className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)", maxWidth: 420, overflowWrap: "anywhere", whiteSpace: "normal" }}>{JSON.stringify(e.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
