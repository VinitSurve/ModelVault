import React, { useEffect, useMemo, useRef, useState } from "react";
import { Copy, RotateCcw, Send, Square, Trash2 } from "lucide-react";
import { ApiError, createApiClient, fmtBytes } from "../api";
import { Markdown } from "../components/Markdown";
import type { ChatTurn, ConnectionSettings, ModeRecommendation, ModelRecord, ServerStatus } from "../types";

interface Props {
  settings: ConnectionSettings;
  models: ModelRecord[];
  serverStatus: ServerStatus | null;
  onRefreshStatus: () => void;
}

const HISTORY_KEY = "modelvault_studio_history_v1";

export const StudioPage: React.FC<Props> = ({ settings, models, serverStatus, onRefreshStatus }) => {
  const api = useMemo(() => createApiClient(settings), [settings]);
  const [selectedModelId, setSelectedModelId] = useState<string>(models[0]?.id || "");
  const [modePref, setModePref] = useState<"auto" | "pc-remote" | "mac-local">(settings.defaultMode);
  const [rec, setRec] = useState<ModeRecommendation | null>(null);
  const [messages, setMessages] = useState<ChatTurn[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    } catch {
      return [];
    }
  });
  const [input, setInput] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("You are a concise, helpful engineering assistant.");
  const [temperature, setTemperature] = useState(0.2);
  const [topP, setTopP] = useState(0.95);
  const [maxTokens, setMaxTokens] = useState(256);
  const [seed, setSeed] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingRemote, setLoadingRemote] = useState(false);
  const [err, setErr] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!selectedModelId && models[0]?.id) setSelectedModelId(models[0].id);
  }, [models, selectedModelId]);

  useEffect(() => {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(messages.slice(-60)));
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (!selectedModelId || !settings.serverUrl || !settings.apiKey) {
      setRec(null);
      return;
    }
    let cancelled = false;
    api
      .recommendModes({
        model_id: selectedModelId,
        preference: modePref,
        mac_runtime_available: Boolean(settings.localLlamaUrl),
      })
      .then((r) => {
        if (!cancelled) setRec(r);
      })
      .catch(() => {
        if (!cancelled) setRec(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedModelId, modePref, settings.serverUrl, settings.apiKey, settings.localLlamaUrl]);

  const activeModel = models.find((m) => m.id === selectedModelId) || null;
  const resolvedMode: "pc-remote" | "mac-local" | null =
    modePref === "auto" ? rec?.recommended_mode ?? null : modePref;

  async function handleLoadRemote() {
    if (!selectedModelId) return;
    setLoadingRemote(true);
    setErr("");
    try {
      await api.loadRemote(selectedModelId, 2048);
      onRefreshStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setLoadingRemote(false);
    }
  }

  async function handleUnloadRemote() {
    setErr("");
    try {
      await api.unloadRemote();
      onRefreshStatus();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }

  async function runGeneration(promptMessages: { role: "system" | "user" | "assistant"; content: string }[]) {
    if (!resolvedMode) {
      setErr(rec?.explanation || "No feasible inference mode is currently available for this model.");
      return;
    }
    setErr("");
    setBusy(true);
    const ac = new AbortController();
    abortRef.current = ac;
    const turnId = crypto.randomUUID();
    const t0 = performance.now();
    let ttft: number | undefined;
    let tokPerSec: number | undefined;
    let acc = "";

    setMessages((prev) => [
      ...prev,
      { id: turnId, role: "assistant", content: "", mode: resolvedMode, modelSlug: activeModel?.slug },
    ]);

    try {
      const payload: Record<string, unknown> = {
        messages: promptMessages,
        temperature,
        top_p: topP,
        max_tokens: maxTokens,
      };
      if (resolvedMode === "pc-remote" && activeModel) payload.model_id = activeModel.id;
      if (seed.trim()) payload.seed = Number(seed);

      await api.streamChat(
        resolvedMode,
        payload,
        ac.signal,
        (delta) => {
          if (ttft === undefined) ttft = (performance.now() - t0) / 1000;
          acc += delta;
          setMessages((prev) => prev.map((m) => (m.id === turnId ? { ...m, content: acc } : m)));
        },
        (tps) => {
          tokPerSec = tps;
        },
      );
      const totalS = (performance.now() - t0) / 1000;
      setMessages((prev) =>
        prev.map((m) => (m.id === turnId ? { ...m, content: acc, ttftS: ttft, totalS, tokPerSec } : m)),
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError") {
        setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  async function handleSend() {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    const userMsg: ChatTurn = { id: crypto.randomUUID(), role: "user", content: text };
    const next = [...messages, userMsg];
    setMessages(next);
    const apiMsgs = [
      ...(systemPrompt.trim() ? [{ role: "system" as const, content: systemPrompt.trim() }] : []),
      ...next.map((m) => ({ role: m.role, content: m.content })),
    ];
    await runGeneration(apiMsgs);
  }

  async function handleRegenerate() {
    if (busy || messages.length === 0) return;
    const trimmed = messages[messages.length - 1].role === "assistant" ? messages.slice(0, -1) : messages;
    if (trimmed.length === 0) return;
    setMessages(trimmed);
    const apiMsgs = [
      ...(systemPrompt.trim() ? [{ role: "system" as const, content: systemPrompt.trim() }] : []),
      ...trimmed.map((m) => ({ role: m.role, content: m.content })),
    ];
    await runGeneration(apiMsgs);
  }

  return (
    <div className="studio-layout">
      <div className="studio-chat">
        <div className="studio-bar">
          <select
            value={selectedModelId}
            onChange={(e) => setSelectedModelId(e.target.value)}
            aria-label="Select model"
          >
            {models.length === 0 && <option value="">No registered models</option>}
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.display_name} ({m.versions[0]?.format.toUpperCase() || "?"})
              </option>
            ))}
          </select>

          <select
            value={modePref}
            onChange={(e) => setModePref(e.target.value as "auto" | "pc-remote" | "mac-local")}
            aria-label="Inference mode"
          >
            <option value="auto">Auto mode</option>
            <option value="pc-remote">PC Remote (Windows CPU)</option>
            <option value="mac-local">Mac Local (M5 Metal)</option>
          </select>

          <span className={`badge ${resolvedMode === "mac-local" ? "badge-blue" : resolvedMode === "pc-remote" ? "badge-amber" : "badge-red"}`}>
            Target: {resolvedMode === "mac-local" ? "Mac M5 Local" : resolvedMode === "pc-remote" ? "Windows PC CPU" : "Unavailable"}
          </span>

          {resolvedMode === "pc-remote" && (
            <>
              <button
                type="button"
                className="btn btn-sm"
                onClick={handleLoadRemote}
                disabled={loadingRemote || !selectedModelId}
              >
                {loadingRemote ? "Loading..." : "Load on PC"}
              </button>
              {serverStatus?.inference.active_model_id && (
                <button type="button" className="btn btn-sm" onClick={handleUnloadRemote}>
                  Unload PC
                </button>
              )}
            </>
          )}

          <div className="spacer" />
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setMessages([])}
            disabled={busy || messages.length === 0}
          >
            <Trash2 size={13} /> Clear
          </button>
        </div>

        <div className="chat-scroll">
          {err && <div className="banner banner-err">{err}</div>}
          {rec && (
            <div className={`banner ${rec.recommended_mode ? "" : "banner-warn"}`} style={{ maxWidth: 820, margin: "0 auto", width: "100%" }}>
              <span>{rec.explanation}</span>
            </div>
          )}
          {messages.length === 0 && (
            <div className="empty">
              Select a model and execution mode above, then send a prompt. Responses stream incrementally directly from the selected runtime.
            </div>
          )}
          {messages.map((m) => (
            <div className={`msg ${m.role}`} key={m.id}>
              <div className="msg-role">
                <span>{m.role === "user" ? "You" : m.modelSlug || "Assistant"}</span>
                {m.mode && (
                  <span className={`badge ${m.mode === "mac-local" ? "badge-blue" : "badge-neutral"}`}>
                    {m.mode === "mac-local" ? "M5 Metal" : "Windows CPU"}
                  </span>
                )}
                <div className="spacer" />
                {m.role === "assistant" && m.content && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => navigator.clipboard.writeText(m.content)}
                  >
                    <Copy size={12} /> Copy
                  </button>
                )}
              </div>
              <div className="msg-body">
                {m.content ? <Markdown content={m.content} /> : <span style={{ color: "var(--ink-dim)" }}>Generating...</span>}
              </div>
              {m.role === "assistant" && (m.ttftS !== undefined || m.totalS !== undefined) && (
                <div className="msg-meta">
                  {m.ttftS !== undefined && <span>TTFT {m.ttftS.toFixed(3)}s</span>}
                  {m.totalS !== undefined && <span>Total {m.totalS.toFixed(2)}s</span>}
                  {m.tokPerSec !== undefined && <span>{m.tokPerSec.toFixed(1)} tok/s</span>}
                </div>
              )}
            </div>
          ))}
          <div ref={endRef} />
        </div>

        <div className="chat-composer">
          <div className="composer-inner">
            <textarea
              placeholder="Send a prompt (Enter to send, Shift+Enter for newline)..."
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void handleSend();
                }
              }}
              disabled={busy}
            />
            {busy ? (
              <button type="button" className="btn btn-danger" onClick={() => abortRef.current?.abort()}>
                <Square size={14} /> Stop
              </button>
            ) : (
              <>
                <button
                  type="button"
                  className="btn"
                  onClick={handleRegenerate}
                  disabled={messages.length === 0}
                  title="Regenerate last response"
                >
                  <RotateCcw size={14} />
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleSend}
                  disabled={!input.trim() || !resolvedMode}
                >
                  <Send size={14} /> Send
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      <aside className="studio-side">
        <div className="panel-title">Generation Parameters</div>
        <label className="field">
          System prompt
          <textarea rows={3} value={systemPrompt} onChange={(e) => setSystemPrompt(e.target.value)} />
        </label>
        <label className="field">
          Temperature ({temperature.toFixed(2)})
          <input type="range" min={0} max={2} step={0.05} value={temperature} onChange={(e) => setTemperature(Number(e.target.value))} />
        </label>
        <label className="field">
          Top-p ({topP.toFixed(2)})
          <input type="range" min={0.1} max={1} step={0.05} value={topP} onChange={(e) => setTopP(Number(e.target.value))} />
        </label>
        <label className="field">
          Max tokens
          <input type="number" min={1} max={8192} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} />
        </label>
        <label className="field">
          Seed (optional)
          <input type="text" placeholder="e.g. 42" value={seed} onChange={(e) => setSeed(e.target.value)} />
        </label>

        <div className="panel-title" style={{ marginTop: 8 }}>Runtime State</div>
        <div className="metric-sub">
          PC active model: <span className="mono">{serverStatus?.inference.active_model_slug || "none"}</span>
        </div>
        <div className="metric-sub">
          PC free RAM: <span className="mono">{fmtBytes(serverStatus?.system.memory.available_bytes)}</span>
        </div>
        <div className="metric-sub">
          Mac-local bridge: <span className="mono">{settings.localLlamaUrl || "not set"}</span>
        </div>
        <div className="metric-sub" style={{ color: "var(--ink-dim)" }}>
          To run Mode A from the browser, start the model via <code className="inline-code">modelvault inference load --mode mac-local</code> and set the bridge URL in Settings.
        </div>
      </aside>
    </div>
  );
};
