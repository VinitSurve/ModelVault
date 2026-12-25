# Dashboard Guide

The ModelVault Dashboard is a React + TypeScript (Vite) single-page application communicating directly with `/api/v1`.

## Access Options
1. **Served directly by the Windows server (recommended):** Build `dashboard/dist` (`npm run build`) and set `MODELVAULT_DASHBOARD_DIST` to `dashboard/dist` in `E:\ModelVault\.env`. Open `https://<WINDOWS_IP>:8443` after trusting the local server certificate.
2. **Local Vite dev server on Mac:** Run `cd dashboard && npm run dev` (`http://127.0.0.1:5173`) and configure the Windows server URL in **Settings**.

## Credential Handling in Browser
- The API key is stored in **`sessionStorage`** (tab-session memory only) — never persisted in `localStorage` or sent to third-party services.
- Closing the browser tab clears the API key automatically.

## Views
1. **Overview** — Real server online/offline state, model/device/key counts, Windows RAM & storage utilization (`psutil`), runtime status, database integrity check, and recent audit events.
2. **Model Library** — Search/filter by format & mode, inspect full versions/SHA-256/compatibility, register manually ingested models, trigger integrity re-verification, or remove registration / delete managed files with explicit confirmation.
3. **Inference Studio** — Model selector, mode selector (`auto`, `pc-remote`, `mac-local`), live mode recommendation banner, PC load/unload buttons, streaming SSE chat with markdown & code-block copy, stop generation (`AbortController`), regenerate, clear, conversation history (`localStorage`), generation parameters (`system prompt`, `temperature`, `top_p`, `max_tokens`, `seed`), and real reported TTFT/duration/tok/s metrics.
   - **Browser Mode A limitation:** Browsers cannot create macOS RAM disks or load local weights directly. To run **Mode A** (`mac-local`) from the browser, first initiate loading via CLI (`modelvault inference load <slug> --mode mac-local`) and configure the loopback bridge URL (`http://127.0.0.1:18091`) in **Settings**. Because the browser does not supply Mac memory telemetry, the server's `auto` mode selector fails safe and recommends `pc-remote` unless Mac telemetry is provided.
4. **Devices** — Register devices, view last-seen status, revoke devices (cascades immediately to associated API keys).
5. **Projects** — Create and inspect project namespaces.
6. **API Keys** — Create scoped keys, copy plaintext secret **once** from the warning modal, rotate keys, and revoke keys.
7. **Activity / Audit** — Filter append-only audit log entries by event type or outcome.
8. **Settings** — Server URL, session API key, Mac-local bridge URL, default inference mode, and connection test.
