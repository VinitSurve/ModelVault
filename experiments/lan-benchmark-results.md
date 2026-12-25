# Phase 1 — Bidirectional LAN Benchmark Results (Measured)

- **Date:** 2026-12-25
- **Server:** Windows 10 Pro (`192.168.0.108:18080`, `Realtek PCIe GbE`, **negotiated `100 Mbps`**)
- **Client:** MacBook Air M5 (`192.168.0.104`, Wi-Fi `802.11n` 2.4 GHz 20 MHz, **`144 Mbps` PHY**)
- **Transport:** **HTTPS / TLS** with ephemeral self-signed SAN certificate (`sha256_der=b8100c3017e565518bf1330675271a62e8bfe611afc09a227e37a49aa5b288c2` pinned out-of-band via CRD console) + ephemeral random test token (`X-Test-Token`, discarded after run)
- **Tool:** `experiments/lan_bench.py` (stdlib-only; incompressible 16 MiB RAM buffer; zero intentional disk writes; loopback sanity previously verified at ~12–21 Gbps)
- **Raw JSON dump:** `benchmark_results/lan_bench_win_mac_20261225.json` (gitignored)

## Verification Checks
| Check | Result |
|---|---|
| TLS cert DER SHA-256 match | **PASS** (exact match) |
| Missing `X-Test-Token` | **`401`** (expected `401`) |
| Invalid `X-Test-Token` | **`401`** (expected `401`) |
| Full `16 MiB` GET | `200`, `16777216` bytes |
| Range `bytes=0-1048575` | `206`, `1048576` bytes, **SHA-256 match = true** |
| Range `bytes=5242880-6291455` | `206`, `1048576` bytes, **SHA-256 match = true** |

## Latency (20 Fresh HTTPS/TLS Connections to `/ping`)
- **Min:** `17.33 ms`
- **Avg:** `27.32 ms`
- **P95:** `35.86 ms`
- **Max:** `35.99 ms`
*(Note: includes fresh TCP + TLS handshake per request.)*

## Measured Bidirectional Throughput (64 MiB Incompressible Payload)
| Direction | Streams | Bytes | Elapsed (s) | Throughput (Mbps) | Throughput (MiB/s) |
|---|---:|---:|---:|---:|---:|
| **Win → Mac (Download)** | 1 | `67,108,864` | `11.075` | **`48.48`** | **`5.78`** |
| **Win → Mac (Download)** | 4 (`4×16 MiB`) | `67,108,864` | `7.990` | **`67.19`** | **`8.01`** |
| **Mac → Win (Upload)** | 1 | `67,108,864` | `9.158` | **`58.63`** | **`6.99`** |
| **Mac → Win (Upload)** | 4 (`4×16 MiB`) | `67,108,864` | `8.589` | **`62.50`** | **`7.45`** |

*(Server-side upload measurement for 1-stream: `9.1191 s`, `58.87 Mbps`, `7.02 MiB/s`.)*

## Implied Mode A Cold-Load Transfer Times (Current Network)
Calculated strictly from measured Win → Mac HTTPS throughput (`5.78 MiB/s` 1-stream, `8.01 MiB/s` 4-stream):

| Model Size | 1-Stream Transfer | 4-Stream Range Transfer |
|---|---:|---:|
| `469 MiB` (`Qwen2.5-0.5B Q4_K_M`) | ~`81 s` | ~`59 s` |
| `1 GiB` | ~`177 s` (~`3.0 min`) | ~`128 s` (~`2.1 min`) |
| `4 GiB` | ~`709 s` (~`11.8 min`) | ~`511 s` (~`8.5 min`) |
| `8 GiB` | ~`1,417 s` (~`23.6 min`) | ~`1,023 s` (~`17.0 min`) |

## Key Engineering Conclusions
1. **Parallel Range streaming matters:** 4 concurrent Range streams improved Win → Mac throughput by **`+38.6%`** (`5.78` → `8.01 MiB/s`).
2. **Both ends bottleneck cold-loading:** Current throughput is limited by the Mac's 2.4 GHz `802.11n` Wi-Fi (`144 Mbps` PHY), and upgrading Wi-Fi alone will still hit the Windows PC's **`100 Mbps` negotiated Ethernet ceiling** (~`11 MiB/s` practical max) until the Windows NIC/cable/router port reaches `1 Gbps`.
3. **Interactive Mode B is viable on this LAN:** Mode B inference sends only tiny JSON/SSE payloads, unaffected by the ~`8 MiB/s` bandwidth ceiling.
4. **Mode A on multi-GB models is painful until LAN is upgraded:** Even with 4 streams, transferring a 4 GiB model over the current link takes ~8.5 minutes before inference can begin.
