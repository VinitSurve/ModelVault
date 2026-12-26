import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Box,
  Cpu,
  FolderKanban,
  KeyRound,
  LayoutDashboard,
  MessageSquare,
  Plus,
  RefreshCw,
  Server,
  Settings,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { ApiError, createApiClient, fmtBytes, fmtTime } from "./api";
import { AuditPage, DevicesPage, KeysPage, ProjectsPage } from "./pages/SecurityPages";
import { StudioPage } from "./pages/StudioPage";
import type {
  ApiKeyRecord,
  AuditEvent,
  ConnectionSettings,
  DeviceRecord,
  ModelRecord,
  ProjectRecord,
  ServerStatus,
} from "./types";

type NavKey = "overview" | "library" | "studio" | "devices" | "projects" | "keys" | "audit" | "settings";

const SETTINGS_KEY = "modelvault_ui_settings_v1";

function loadSettings(): ConnectionSettings {
  try {
    const raw = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    const sessionKey = sessionStorage.getItem("modelvault_session_key") || "";
    return {
      serverUrl: raw.serverUrl || window.location.origin,
      apiKey: sessionKey,
      localLlamaUrl: raw.localLlamaUrl || "http://127.0.0.1:18091",
      defaultMode: raw.defaultMode || "auto",
    };
  } catch {
    return { serverUrl: window.location.origin, apiKey: "", localLlamaUrl: "http://127.0.0.1:18091", defaultMode: "auto" };
  }
}

export default function App() {
  const [nav, setNav] = useState<NavKey>("overview");
  const [settings, setSettings] = useState<ConnectionSettings>(loadSettings);
  const [draftSettings, setDraftSettings] = useState<ConnectionSettings>(loadSettings);
  const [serverStatus, setServerStatus] = useState<ServerStatus | null>(null);
  const [connError, setConnError] = useState<string>("");
  const [models, setModels] = useState<ModelRecord[]>([]);
  const [devices, setDevices] = useState<DeviceRecord[]>([]);
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [keys, setKeys] = useState<ApiKeyRecord[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);

  // Library UI state
  const [search, setSearch] = useState("");
  const [formatFilter, setFormatFilter] = useState("");
  const [selectedModel, setSelectedModel] = useState<ModelRecord | null>(null);
  const [showRegister, setShowRegister] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ModelRecord | null>(null);
  const [deleteFilesChecked, setDeleteFilesChecked] = useState(false);
  const [regForm, setRegForm] = useState({ slug: "", display_name: "", file_path: "", version_tag: "v1", source_provider: "local", license: "", description: "" });
  const [actionMsg, setActionMsg] = useState<{ text: string; tone: "ok" | "err" } | null>(null);

  const api = useMemo(() => createApiClient(settings), [settings]);

  const refreshAll = useCallback(async () => {
    if (!settings.serverUrl) {
      setServerStatus(null);
      setConnError("Configure your Windows ModelVault server URL in Settings.");
      return;
    }
    if (!settings.apiKey) {
      setServerStatus(null);
      setConnError("Enter an API key in Settings and click Test & Connect.");
      return;
    }
    try {
      const st = await api.status();
      setServerStatus(st);
      setConnError("");
      const [m, d, p, k, a] = await Promise.allSettled([
        api.listModels(),
        api.listDevices(),
        api.listProjects(),
        api.listKeys(),
        api.listAudit({ limit: 100 }),
      ]);
      if (m.status === "fulfilled") setModels(m.value.items);
      if (d.status === "fulfilled") setDevices(d.value.items);
      if (p.status === "fulfilled") setProjects(p.value.items);
      if (k.status === "fulfilled") setKeys(k.value.items);
      if (a.status === "fulfilled") setAuditEvents(a.value.items);
    } catch (e) {
      setServerStatus(null);
      setConnError(e instanceof ApiError ? `${e.code}: ${e.message}` : "Windows server is unreachable or offline.");
    }
  }, [api, settings.serverUrl]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  function saveSettings(next: ConnectionSettings) {
    setSettings(next);
    setDraftSettings(next);
    // Keep API key in sessionStorage ONLY (never persisted in localStorage).
    localStorage.setItem(
      SETTINGS_KEY,
      JSON.stringify({ serverUrl: next.serverUrl, localLlamaUrl: next.localLlamaUrl, defaultMode: next.defaultMode }),
    );
    if (next.apiKey) sessionStorage.setItem("modelvault_session_key", next.apiKey);
    else sessionStorage.removeItem("modelvault_session_key");
  }

  const filteredModels = models.filter((m) => {
    const q = search.trim().toLowerCase();
    const okQ = !q || m.slug.toLowerCase().includes(q) || m.display_name.toLowerCase().includes(q) || m.source_provider.toLowerCase().includes(q);
    const okF = !formatFilter || m.versions.some((v) => v.format === formatFilter);
    return okQ && okF;
  });

  const memPct = serverStatus?.system.memory.percent ?? 0;
  const storageTotal = serverStatus?.system.storage.total_bytes || 1;
  const storageUsedPct = serverStatus ? (serverStatus.system.storage.used_bytes / storageTotal) * 100 : 0;

  const navItems: { key: NavKey; label: string; icon: React.ReactNode }[] = [
    { key: "overview", label: "Overview", icon: <LayoutDashboard size={16} /> },
    { key: "library", label: "Model Library", icon: <Box size={16} /> },
    { key: "studio", label: "Inference Studio", icon: <MessageSquare size={16} /> },
    { key: "devices", label: "Devices", icon: <Cpu size={16} /> },
    { key: "projects", label: "Projects", icon: <FolderKanban size={16} /> },
    { key: "keys", label: "API Keys", icon: <KeyRound size={16} /> },
    { key: "audit", label: "Activity / Audit", icon: <Activity size={16} /> },
    { key: "settings", label: "Settings", icon: <Settings size={16} /> },
  ];

  async function handleRegisterModel(e: React.FormEvent) {
    e.preventDefault();
    setActionMsg(null);
    try {
      await api.registerModel({
        slug: regForm.slug.trim(),
        display_name: regForm.display_name.trim(),
        version_tag: regForm.version_tag.trim() || "v1",
        source_provider: regForm.source_provider.trim() || "local",
        license: regForm.license.trim(),
        description: regForm.description.trim(),
        files: [{ relative_path: regForm.file_path.trim(), role: "weights" }],
      });
      setShowRegister(false);
      setRegForm({ slug: "", display_name: "", file_path: "", version_tag: "v1", source_provider: "local", license: "", description: "" });
      setActionMsg({ text: "Model registered successfully.", tone: "ok" });
      await refreshAll();
    } catch (ex) {
      setActionMsg({ text: ex instanceof ApiError ? `${ex.code}: ${ex.message}` : String(ex), tone: "err" });
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Server size={15} /></div>
          <span>ModelVault</span>
        </div>
        <nav className="sidebar-nav">
          {navItems.map((it) => (
            <button key={it.key} type="button" className={`nav-item ${nav === it.key ? "active" : ""}`} onClick={() => setNav(it.key)}>
              {it.icon}
              <span>{it.label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
            <span className={`dot ${serverStatus ? "dot-green" : "dot-red"}`} />
            <span>{serverStatus ? "Windows PC Online" : "Windows PC Offline"}</span>
          </div>
          {serverStatus && (
            <div className="mono" style={{ fontSize: 11, color: "var(--ink-dim)" }}>
              v{serverStatus.version} · {serverStatus.tls_enabled ? "TLS" : "HTTP"}
            </div>
          )}
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-title">{navItems.find((x) => x.key === nav)?.label}</div>
          <div className="topbar-right">
            {serverStatus?.inference.active_model_slug && (
              <span className="badge badge-blue">PC Active: {serverStatus.inference.active_model_slug}</span>
            )}
            <button type="button" className="btn btn-sm" onClick={() => void refreshAll()}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </header>

        {nav === "studio" ? (
          <div className="content-full">
            <StudioPage settings={settings} models={models} serverStatus={serverStatus} onRefreshStatus={() => void refreshAll()} />
          </div>
        ) : nav === "devices" ? (
          <DevicesPage devices={devices} api={api} onReload={() => void refreshAll()} />
        ) : nav === "projects" ? (
          <ProjectsPage projects={projects} api={api} onReload={() => void refreshAll()} />
        ) : nav === "keys" ? (
          <KeysPage keys={keys} devices={devices} projects={projects} api={api} onReload={() => void refreshAll()} />
        ) : nav === "audit" ? (
          <AuditPage events={auditEvents} />
        ) : nav === "settings" ? (
          <div className="content">
            <form
              className="panel"
              style={{ maxWidth: 680 }}
              onSubmit={(e) => {
                e.preventDefault();
                saveSettings(draftSettings);
              }}
            >
              <div className="panel-title" style={{ marginBottom: 14 }}>Connection & Runtime Settings</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <label className="field" htmlFor="mv-server-url">
                  Windows Server URL
                  <input id="mv-server-url" name="serverUrl" value={draftSettings.serverUrl} onChange={(e) => setDraftSettings({ ...draftSettings, serverUrl: e.target.value })} placeholder="https://192.168.0.108:8443" />
                </label>
                <label className="field" htmlFor="mv-api-key">
                  API Key (stored in browser session memory only — never written to localStorage)
                  <input id="mv-api-key" name="apiKey" type="password" autoComplete="off" value={draftSettings.apiKey} onChange={(e) => setDraftSettings({ ...draftSettings, apiKey: e.target.value })} placeholder="mv_live_..." />
                </label>
                <label className="field" htmlFor="mv-local-bridge">
                  Mac-Local llama-server Bridge URL (for Mode A in Inference Studio)
                  <input id="mv-local-bridge" name="localLlamaUrl" value={draftSettings.localLlamaUrl} onChange={(e) => setDraftSettings({ ...draftSettings, localLlamaUrl: e.target.value })} placeholder="http://127.0.0.1:18091" />
                </label>
                <label className="field" htmlFor="mv-default-mode">
                  Default Inference Mode
                  <select id="mv-default-mode" name="defaultMode" value={draftSettings.defaultMode} onChange={(e) => setDraftSettings({ ...draftSettings, defaultMode: e.target.value as ConnectionSettings["defaultMode"] })}>
                    <option value="auto">Automatic recommendation</option>
                    <option value="mac-local">Mac Local (M5 Metal)</option>
                    <option value="pc-remote">PC Remote (Windows CPU)</option>
                  </select>
                </label>
                <div className="toolbar">
                  <button type="submit" className="btn btn-primary">Test & Connect</button>
                  {connError ? <span style={{ color: "var(--red)", fontSize: 12.5 }}>{connError}</span> : serverStatus ? <span style={{ color: "var(--green)", fontSize: 12.5 }}>Connected to {serverStatus.system.hostname}</span> : null}
                </div>
              </div>
            </form>
          </div>
        ) : nav === "library" ? (
          <div className="content">
            {actionMsg && <div className={`banner ${actionMsg.tone === "ok" ? "banner-ok" : "banner-err"}`}>{actionMsg.text}</div>}
            <div className="toolbar">
              <input placeholder="Search slug, name, provider..." value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 280 }} />
              <select value={formatFilter} onChange={(e) => setFormatFilter(e.target.value)}>
                <option value="">All formats</option>
                <option value="gguf">GGUF</option>
                <option value="safetensors">Safetensors</option>
                <option value="mlx">MLX</option>
              </select>
              <div className="spacer" />
              <button type="button" className="btn btn-primary" onClick={() => setShowRegister(true)}>
                <Plus size={14} /> Register Model
              </button>
            </div>
            <div className="panel">
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Model</th><th>Format / Quant</th><th>Size</th><th>Compatibility</th><th>Status</th><th /></tr></thead>
                  <tbody>
                    {filteredModels.length === 0 && <tr><td colSpan={6} className="empty">No models registered yet. Place a GGUF file in managed storage and register it.</td></tr>}
                    {filteredModels.map((m) => {
                      const v = m.versions[0];
                      return (
                        <tr key={m.id}>
                          <td>
                            <strong>{m.display_name}</strong>
                            <div className="mono" style={{ fontSize: 11.5, color: "var(--ink-dim)" }}>{m.slug} · {m.source_provider}</div>
                          </td>
                          <td className="mono">{v ? `${v.format.toUpperCase()} ${v.quantization}` : "—"}</td>
                          <td className="mono">{v ? fmtBytes(v.total_size_bytes) : "—"}</td>
                          <td>
                            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                              {v?.compatibility.filter((c) => c.is_supported).map((c) => (
                                <span key={c.target_mode} className={`badge ${c.target_mode === "mac-local" ? "badge-blue" : "badge-neutral"}`}>{c.target_mode}</span>
                              ))}
                            </div>
                          </td>
                          <td><span className={`badge ${v?.status === "ready" ? "badge-green" : "badge-amber"}`}>{v?.status || "empty"}</span></td>
                          <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                            <button type="button" className="btn btn-sm" style={{ marginRight: 6 }} onClick={() => setSelectedModel(m)}>Inspect</button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              style={{ marginRight: 6 }}
                              onClick={async () => {
                                setActionMsg(null);
                                try {
                                  const r = await api.verifyModel(m.id);
                                  const statuses = r.versions.map((x) => `${x.version_tag}=${x.status}`).join(", ");
                                  const allOk = r.versions.every((x) => x.status === "ready");
                                  setActionMsg({ text: `Verified ${m.slug}: ${statuses}`, tone: allOk ? "ok" : "err" });
                                  await refreshAll();
                                } catch (ex) {
                                  setActionMsg({ text: ex instanceof ApiError ? `${ex.code}: ${ex.message}` : String(ex), tone: "err" });
                                }
                              }}
                            >
                              <ShieldCheck size={12} /> Verify
                            </button>
                            <button type="button" className="btn btn-sm btn-danger" aria-label={`Remove ${m.display_name}`} onClick={() => { setDeleteTarget(m); setDeleteFilesChecked(false); }}>
                              <Trash2 size={12} />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : (
          <div className="content">
            {connError && (
              <div className="banner banner-warn">
                <span>{connError}</span>
                <button type="button" className="btn btn-sm" onClick={() => setNav("settings")}>Open Settings</button>
              </div>
            )}
            <div className="grid-4">
              <div className="panel">
                <div className="metric-label">Central Server</div>
                <div className="metric-value">{serverStatus ? "Online" : "Offline"}</div>
                <div className="metric-sub">{serverStatus ? `${serverStatus.system.hostname} (${serverStatus.system.os})` : "Not connected"}</div>
              </div>
              <div className="panel">
                <div className="metric-label">Models / Versions</div>
                <div className="metric-value">{serverStatus ? `${serverStatus.counts.models} / ${serverStatus.counts.versions}` : "—"}</div>
                <div className="metric-sub">
                  {serverStatus
                    ? `${serverStatus.counts.devices} ${serverStatus.counts.devices === 1 ? "device" : "devices"} · ${serverStatus.counts.active_keys} ${serverStatus.counts.active_keys === 1 ? "active key" : "active keys"}`
                    : "—"}
                </div>
              </div>
              <div className="panel">
                <div className="metric-label">Windows RAM Free</div>
                <div className="metric-value">{fmtBytes(serverStatus?.system.memory.available_bytes)}</div>
                <div className="progress-track"><div className={`progress-fill ${memPct > 85 ? "danger" : memPct > 70 ? "warn" : ""}`} style={{ width: `${memPct}%` }} /></div>
                <div className="metric-sub">{serverStatus ? `${memPct.toFixed(1)}% used of ${fmtBytes(serverStatus.system.memory.total_bytes)}` : "—"}</div>
              </div>
              <div className="panel">
                <div className="metric-label">Managed Storage Free</div>
                <div className="metric-value">{fmtBytes(serverStatus?.system.storage.free_bytes)}</div>
                <div className="progress-track"><div className="progress-fill" style={{ width: `${storageUsedPct}%` }} /></div>
                <div className="metric-sub">{serverStatus ? `${fmtBytes(serverStatus.system.storage.total_bytes)} total` : "—"}</div>
              </div>
            </div>

            <div className="grid-2">
              <div className="panel">
                <div className="panel-header"><span className="panel-title">Runtime Status</span></div>
                {serverStatus ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8, fontSize: 13 }}>
                    <div>Mode B (PC CPU): <span className={`badge ${serverStatus.inference.state === "ready" ? "badge-green" : "badge-neutral"}`}>{serverStatus.inference.state}</span></div>
                    <div>Active Model: <span className="mono">{serverStatus.inference.active_model_slug || "none"}</span></div>
                    <div>Binary Available: <span className="mono">{serverStatus.inference.binary_available ? "yes" : "no"}</span></div>
                    <div>Database Integrity: <span className={`badge ${serverStatus.database.healthy ? "badge-green" : "badge-red"}`}>{serverStatus.database.detail}</span></div>
                    <div>GPU Acceleration (PC): <span className="mono">false (CPU only)</span></div>
                  </div>
                ) : (
                  <div className="empty">Connect to the Windows server to inspect real telemetry.</div>
                )}
              </div>

              <div className="panel">
                <div className="panel-header">
                  <span className="panel-title">Recent Activity</span>
                  <button type="button" className="btn btn-sm" onClick={() => setNav("audit")}>View all</button>
                </div>
                {auditEvents.length === 0 ? (
                  <div className="empty">No audit events recorded yet.</div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    {auditEvents.slice(0, 6).map((e) => (
                      <div key={e.id} style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, borderBottom: "1px solid var(--border)", paddingBottom: 6 }}>
                        <span className="mono">{e.event_type}</span>
                        <span className={`badge ${e.outcome === "success" ? "badge-green" : "badge-red"}`}>{e.outcome}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {showRegister && (
        <div className="modal-backdrop">
          <form className="modal" onSubmit={handleRegisterModel}>
            <div className="modal-title">Register Model (Manual Ingestion)</div>
            <label className="field">Slug <input required pattern="^[a-z0-9][a-z0-9._\-]*$" value={regForm.slug} onChange={(e) => setRegForm({ ...regForm, slug: e.target.value })} placeholder="qwen2.5-0.5b" /></label>
            <label className="field">Display Name <input required value={regForm.display_name} onChange={(e) => setRegForm({ ...regForm, display_name: e.target.value })} placeholder="Qwen 2.5 0.5B Instruct" /></label>
            <label className="field">Relative Path inside MODELVAULT_STORAGE_DIR <input required value={regForm.file_path} onChange={(e) => setRegForm({ ...regForm, file_path: e.target.value })} placeholder="qwen/qwen2.5-0.5b-instruct-q4_k_m.gguf" /></label>
            <div className="grid-2">
              <label className="field">Version Tag <input value={regForm.version_tag} onChange={(e) => setRegForm({ ...regForm, version_tag: e.target.value })} /></label>
              <label className="field">Provider <input value={regForm.source_provider} onChange={(e) => setRegForm({ ...regForm, source_provider: e.target.value })} /></label>
            </div>
            <label className="field">Description <textarea rows={2} value={regForm.description} onChange={(e) => setRegForm({ ...regForm, description: e.target.value })} /></label>
            <div className="modal-actions">
              <button type="button" className="btn" onClick={() => setShowRegister(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Register</button>
            </div>
          </form>
        </div>
      )}

      {selectedModel && (
        <div className="modal-backdrop" onClick={() => setSelectedModel(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 680 }}>
            <div className="modal-title">{selectedModel.display_name}</div>
            <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>{selectedModel.slug} · {selectedModel.source_provider} · {fmtTime(selectedModel.created_at)}</div>
            <div style={{ fontSize: 13 }}>{selectedModel.description || "No description."}</div>
            {selectedModel.versions.map((v) => (
              <div className="panel" key={v.id} style={{ background: "var(--bg)" }}>
                <div className="panel-header">
                  <span className="mono"><strong>{v.version_tag}</strong> · {v.format.toUpperCase()} {v.quantization}</span>
                  <span className="mono" style={{ fontSize: 12 }}>{fmtBytes(v.total_size_bytes)}</span>
                </div>
                <div style={{ fontSize: 12, color: "var(--ink-muted)", marginBottom: 8 }}>
                  Arch: {v.architecture || "—"} | Context: {v.context_length ?? "—"}
                </div>
                {v.files.map((f) => (
                  <div key={f.id} className="mono" style={{ fontSize: 11.5, marginBottom: 4 }}>
                    {f.relative_path} ({fmtBytes(f.size_bytes)}) — SHA-256: {f.sha256.slice(0, 16)}…
                  </div>
                ))}
                <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 4 }}>
                  {v.compatibility.map((c) => (
                    <div key={c.target_mode} style={{ fontSize: 12 }}>
                      <span className={`badge ${c.is_supported ? "badge-green" : "badge-red"}`}>{c.target_mode}</span> {c.notes}
                    </div>
                  ))}
                </div>
              </div>
            ))}
            <div className="modal-actions">
              <button type="button" className="btn" onClick={() => setSelectedModel(null)}>Close</button>
            </div>
          </div>
        </div>
      )}

      {deleteTarget && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="modal-title">Remove {deleteTarget.display_name}?</div>
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              Removing the registration deletes metadata from SQLite. Optionally delete the managed weight files on Windows disk as well.
            </div>
            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
              <input type="checkbox" checked={deleteFilesChecked} onChange={(e) => setDeleteFilesChecked(e.target.checked)} />
              Also permanently delete managed model files on Windows storage
            </label>
            <div className="modal-actions">
              <button type="button" className="btn" onClick={() => setDeleteTarget(null)}>Cancel</button>
              <button
                type="button"
                className="btn btn-danger"
                onClick={async () => {
                  setActionMsg(null);
                  try {
                    await api.deleteModel(deleteTarget.id, deleteFilesChecked, deleteFilesChecked);
                    setDeleteTarget(null);
                    setActionMsg({ text: `Removed ${deleteTarget.slug}.`, tone: "ok" });
                    await refreshAll();
                  } catch (ex) {
                    setActionMsg({ text: ex instanceof ApiError ? `${ex.code}: ${ex.message}` : String(ex), tone: "err" });
                    setDeleteTarget(null);
                  }
                }}
              >
                Confirm Remove
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
