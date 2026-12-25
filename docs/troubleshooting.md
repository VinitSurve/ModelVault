# Troubleshooting

## Windows server unreachable / offline from Mac
- Confirm Windows PC is powered on and not sleeping.
- Verify `modelvault-server` is running on the PC (`Get-NetTCPConnection -LocalPort 8443`).
- Verify Windows Firewall has an inbound TCP rule for port `8443` on the **`Private`** profile only (never Public).
- Confirm the Windows PC's IP hasn't changed via DHCP (reserve a static DHCP lease on your router).
- Check `modelvault doctor` on the Mac.

## TLS / certificate verification errors
- Ensure the Mac trusts or pins the server's `server-cert.pem` via `--ca-cert /path/to/server-cert.pem`.
- Ensure the cert's Subject Alternative Name (`SAN`) includes the current Windows LAN IP; regenerate with `modelvault-server gen-cert --out-dir E:\ModelVault\certs --ip <NEW_IP>` if the IP changed.

## `401 Unauthorized` / `403 Forbidden`
- `401`: API key is missing, malformed, rotated, expired, or revoked (or its device was revoked). Re-pair via `modelvault server connect`.
- `403`: Key is valid but lacks the required scope (e.g., `models:read` for file streaming or `inference:run` for chat). Create/rotate a key with the needed scope.

## Slow Mode A model transfer
- Phase 1 measured Windows Ethernet negotiated at **`100 Mbps`** and Mac Wi-Fi on **2.4 GHz `802.11n` (`144 Mbps` PHY)**, yielding `3.89–8.01 MiB/s`.
- Upgrading the Windows cable/router port to **1 Gbps** and switching the Mac to **5 GHz Wi-Fi / Ethernet** gives the largest speedup.
- Ensure `--streams 4` (default) is enabled for parallel Range streaming.

## Mac-local load rejected (insufficient memory)
- Pre-flight check accounts for RAM-disk double-buffering (`~2.4×` model size measured on `0.5B`) + KV cache + safety reserve.
- Close memory-heavy apps, try a smaller quantization, or switch to `--mode pc-remote`.

## Orphaned Mac RAM disk or `llama-server`
- Run `modelvault inference unload --mode mac-local`.
- Inspect manually with `ls /Volumes` and `ps aux | grep llama-server`; detach with `hdiutil detach -force /dev/diskN`.

## `llama-server` binary missing on Windows or Mac
- Windows: set `MODELVAULT_LLAMA_BIN=E:\ModelVault\bin\llama-server.exe` in `E:\ModelVault\.env`.
- Mac: pass `--llama-bin /path/to/llama-server` during `modelvault server connect`.
