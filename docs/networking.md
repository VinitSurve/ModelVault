# Networking Guide

## Topology (Phase 1–5: Home LAN First)

```text
[Windows PC (Ethernet)] <---> [Home Router] <---> [MacBook Air M5 (Wi-Fi / Ethernet)]
```

- **Chrome Remote Desktop** is strictly an out-of-band administration channel to manage the Windows PC. It does **not** carry ModelVault API or model-weight traffic and does not replace authentication.
- **No port forwarding** on the home router for ModelVault.

## Addressing Recommendations
- Reserve a static DHCP lease on the home router for the Windows PC's Ethernet MAC address so `MODELVAULT_SERVER_URL` remains stable across reboots.
- Record link speed on both sides (Windows Ethernet NIC link speed, Mac Wi-Fi PHY rate / band / channel width) before benchmarking.

## Transport Protocols
- **Control plane:** REST/JSON over HTTPS with a locally trusted development certificate (preferred) — or HTTP **strictly with isolated temporary test credentials** during LAN PoC only. Never send real production API keys over plaintext HTTP.
- **Data plane (Mode A):** Authenticated HTTP/HTTPS streaming with `Accept-Ranges: bytes`, HTTP `206 Partial Content`, chunked reads, and SHA-256 verification.
- **Inference streaming (Mode B):** HTTP/HTTPS `text/event-stream` (Server-Sent Events, SSE) with clean cancellation on client disconnect.
- **Security boundary:** Home LAN Private network profile only. No router port-forwarding or direct public internet exposure.

## Offline & Interruption Handling
Because the Windows PC is not guaranteed to be online 24/7:
- Use short connect timeouts (e.g., 2–3 s) for health probes and clear `server_offline` status messages.
- Use read timeouts tuned for large transfers and token generation latency (first-token time on CPU can be several seconds).
- Never hang the CLI or dashboard indefinitely waiting on an unreachable server.
- On transfer drop during Mode A loading, discard partial in-RAM buffers and surface a clear retryable error (never write partial files to Mac SSD).

## Future Phase: Access Outside the Home LAN
Deferred until LAN PoC and core implementation are stable:
- Evaluate **WireGuard** (self-hosted or router-integrated) or a WireGuard-based private overlay.
- Do not introduce VPN dependencies into the initial LAN proof of concept.
