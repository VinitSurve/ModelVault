# ADR-0006: LAN-First Networking and VPN Deferral

- **Status:** Accepted
- **Date:** 2026-12-25

## Context
The Windows PC is connected to the home router over Ethernet and is not guaranteed to be online 24/7. The user currently accesses the Windows PC remotely via Chrome Remote Desktop.

## Decision
1. **Phase 1–5 target the home LAN first**: Reliable authenticated HTTP/REST access, Range-based large-file streaming, and SSE inference streaming between Windows Ethernet and the Mac on the same local network.
2. **Chrome Remote Desktop is out-of-band administration only**: It does not replace ModelVault's API, authentication, or transport design.
3. **No premature WAN exposure**: Do not port-forward the ModelVault server directly to the public internet.
4. **Remote access outside the LAN is a later phase**: Evaluate WireGuard (or a WireGuard-based overlay) after LAN reliability, auth, and benchmarking are proven. Keep VPN dependencies out of the initial LAN proof of concept.
5. **Graceful offline handling**: Clients must treat the Windows PC as intermittently available, use bounded timeouts, expose server availability status clearly, and never hang silently.

## Consequences
- Avoids unnecessary networking complexity during Phase 1 feasibility tests.
- Keeps security surface small while building core auth and API contracts.
- Optional TLS on LAN can be evaluated in Phase 6 (and is mandatory if ever routing outside a trusted VPN tunnel).
