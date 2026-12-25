#!/usr/bin/env python3
"""Stdlib-only bidirectional LAN throughput and HTTP Range benchmark for ModelVault Phase 1.

Security note:
- Intended strictly for temporary home-LAN feasibility testing.
- Uses an ephemeral, throwaway `--token` supplied at runtime (never production API keys).
- Supports optional TLS (`--cert`/`--key` on server, `--cafile` on client).
- Keeps all payloads in RAM; performs zero intentional disk writes.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import hmac
import http.client
import json
import os
import secrets
import ssl
import statistics
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def build_incompressible_block(size_bytes: int = 16 * 1024 * 1024) -> bytes:
    """Create a deterministic incompressible byte block strictly in RAM."""
    # Expand fast using SHA-256 counter blocks so generation is deterministic across restarts.
    out = bytearray(size_bytes)
    seed = b"ModelVault-Phase1-LAN-Bench-v1"
    view = memoryview(out)
    pos = 0
    idx = 0
    while pos < size_bytes:
        digest = hashlib.sha256(seed + idx.to_bytes(8, "big")).digest()
        # Repeat 64KB chunk using cheap XOR expansion for speed on CPU.
        chunk_len = min(len(digest), size_bytes - pos)
        view[pos : pos + chunk_len] = digest[:chunk_len]
        pos += chunk_len
        idx += 1
        if pos == 65536 and size_bytes > 65536:
            base = bytes(view[:65536])
            b_idx = 1
            while pos < size_bytes:
                rem = min(65536, size_bytes - pos)
                mask = b_idx & 0xFF
                chunk = bytes(b ^ mask for b in base[:rem])
                view[pos : pos + rem] = chunk
                pos += rem
                b_idx += 1
            break
    return bytes(out)


def parse_range(header: str | None, total_size: int) -> tuple[int, int] | None:
    if not header:
        return None
    if not header.startswith("bytes="):
        raise ValueError("Unsupported range unit")
    spec = header[6:].strip()
    if "," in spec:
        raise ValueError("Multi-range requests not supported")
    start_s, end_s = spec.split("-", 1)
    if start_s == "" and end_s == "":
        raise ValueError("Empty range")
    if start_s == "":
        length = int(end_s)
        if length <= 0:
            raise ValueError("Invalid suffix length")
        start = max(0, total_size - length)
        end = total_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s != "" else total_size - 1
    if start < 0 or end < start or end >= total_size:
        raise ValueError("Range out of bounds")
    return start, end


class BenchServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler: type[BaseHTTPRequestHandler], block: bytes, token: str):
        super().__init__(server_address, handler)
        self.block = block
        self.token = token


class BenchHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean during high-throughput tests.

    def _authorized(self) -> bool:
        got = self.headers.get("X-Test-Token", "")
        return hmac.compare_digest(got, self.server.token)  # type: ignore[attr-defined]

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return

        if self.path == "/ping":
            self._send_json(200, {"status": "ok", "ts": time.time()})
            return

        if self.path.startswith("/bench/"):
            try:
                mb = int(self.path.split("/bench/", 1)[1].split("?", 1)[0])
                if mb <= 0 or mb > 2048:
                    raise ValueError("MB must be 1..2048")
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            total_size = mb * 1024 * 1024
            try:
                rng = parse_range(self.headers.get("Range"), total_size)
            except ValueError as exc:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total_size}")
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                return

            if rng is not None:
                start, end = rng
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
            else:
                start, end = 0, total_size - 1
                length = total_size
                self.send_response(200)

            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Connection", "close")
            self.end_headers()

            block = self.server.block  # type: ignore[attr-defined]
            block_len = len(block)
            view = memoryview(block)
            pos = start
            remaining = length
            while remaining > 0:
                offset = pos % block_len
                take = min(remaining, block_len - offset, 1024 * 1024)
                try:
                    self.wfile.write(view[offset : offset + take])
                except (BrokenPipeError, ConnectionResetError):
                    return
                pos += take
                remaining -= take
            return

        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self._authorized():
            # Drain a small amount or just close cleanly.
            self._send_json(401, {"error": "unauthorized"})
            return

        if self.path != "/upload":
            self._send_json(404, {"error": "not_found"})
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        t0 = time.perf_counter()
        received = 0
        while received < content_length:
            to_read = min(1024 * 1024, content_length - received)
            chunk = self.rfile.read(to_read)
            if not chunk:
                break
            received += len(chunk)
        elapsed = time.perf_counter() - t0
        mbps = (received * 8 / 1_000_000) / elapsed if elapsed > 0 else 0.0
        self._send_json(
            200,
            {
                "received_bytes": received,
                "elapsed_s": round(elapsed, 4),
                "mbps": round(mbps, 2),
                "mbytes_per_s": round((received / (1024 * 1024)) / elapsed, 2) if elapsed > 0 else 0.0,
            },
        )


def make_conn(host: str, port: int, use_tls: bool, cafile: str | None, timeout: float = 120.0) -> http.client.HTTPConnection:
    if use_tls:
        ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
        return http.client.HTTPSConnection(host, port, context=ctx, timeout=timeout)
    return http.client.HTTPConnection(host, port, timeout=timeout)


def download_once(host: str, port: int, use_tls: bool, cafile: str | None, token: str, mb: int, range_header: str | None = None) -> tuple[int, int, str, float]:
    conn = make_conn(host, port, use_tls, cafile)
    headers = {"X-Test-Token": token}
    if range_header:
        headers["Range"] = range_header
    t0 = time.perf_counter()
    conn.request("GET", f"/bench/{mb}", headers=headers)
    resp = conn.getresponse()
    hasher = hashlib.sha256()
    total = 0
    while True:
        chunk = resp.read(1024 * 1024)
        if not chunk:
            break
        hasher.update(chunk)
        total += len(chunk)
    elapsed = time.perf_counter() - t0
    status = resp.status
    conn.close()
    return status, total, hasher.hexdigest(), elapsed


def upload_once(host: str, port: int, use_tls: bool, cafile: str | None, token: str, mb: int, block: bytes) -> tuple[int, int, float, dict[str, Any]]:
    total_bytes = mb * 1024 * 1024
    conn = make_conn(host, port, use_tls, cafile)
    t0 = time.perf_counter()
    conn.putrequest("POST", "/upload")
    conn.putheader("X-Test-Token", token)
    conn.putheader("Content-Type", "application/octet-stream")
    conn.putheader("Content-Length", str(total_bytes))
    conn.endheaders()
    sent = 0
    blen = len(block)
    view = memoryview(block)
    while sent < total_bytes:
        offset = sent % blen
        take = min(total_bytes - sent, blen - offset, 1024 * 1024)
        conn.send(view[offset : offset + take])
        sent += take
    resp = conn.getresponse()
    body = resp.read().decode("utf-8", errors="replace")
    elapsed = time.perf_counter() - t0
    status = resp.status
    conn.close()
    return status, sent, elapsed, json.loads(body) if status == 200 else {"raw": body}


def run_server(args: argparse.Namespace) -> None:
    token = args.token or secrets.token_urlsafe(24)
    print(f"Generating 16 MiB deterministic incompressible RAM buffer...", flush=True)
    block = build_incompressible_block(16 * 1024 * 1024)
    srv = BenchServer((args.host, args.port), BenchHandler, block, token)
    scheme = "http"
    if args.cert and args.key:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=args.cert, keyfile=args.key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        scheme = "https"
    print(f"Listening on {scheme}://{args.host}:{args.port} (PID {os.getpid()})", flush=True)
    if not args.token:
        print(f"Ephemeral test token (discard after PoC): {token}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        srv.server_close()


def run_client(args: argparse.Namespace) -> None:
    host, port = args.target_host, args.port
    use_tls = args.tls
    cafile = args.cafile
    token = args.token
    results: dict[str, Any] = {
        "target": f"{'https' if use_tls else 'http'}://{host}:{port}",
        "tls": use_tls,
        "download_mb": args.mb,
        "upload_mb": args.mb,
        "streams": args.streams,
    }

    # 1. Auth check (missing & invalid token)
    for label, hdr in [("missing_token", {}), ("wrong_token", {"X-Test-Token": "invalid-test-token"})]:
        conn = make_conn(host, port, use_tls, cafile, timeout=10.0)
        conn.request("GET", "/ping", headers=hdr)
        resp = conn.getresponse()
        resp.read()
        results[f"auth_{label}_status"] = resp.status
        conn.close()

    # 2. HTTP RTT latency (20 pings)
    rtts: list[float] = []
    for _ in range(20):
        conn = make_conn(host, port, use_tls, cafile, timeout=10.0)
        t0 = time.perf_counter()
        conn.request("GET", "/ping", headers={"X-Test-Token": token})
        resp = conn.getresponse()
        resp.read()
        rtts.append((time.perf_counter() - t0) * 1000.0)
        if resp.status != 200:
            raise SystemExit(f"Ping failed with status {resp.status}")
        conn.close()
    rtts_sorted = sorted(rtts)
    results["http_rtt_ms"] = {
        "min": round(min(rtts), 2),
        "avg": round(statistics.mean(rtts), 2),
        "p95": round(rtts_sorted[int(0.95 * (len(rtts_sorted) - 1))], 2),
        "max": round(max(rtts), 2),
    }

    # 3. HTTP Range correctness check (first 1 MiB + middle 1 MiB of 16 MiB payload)
    status_full, len_full, _, _ = download_once(host, port, use_tls, cafile, token, 16)
    status_r1, len_r1, hash_r1, _ = download_once(host, port, use_tls, cafile, token, 16, "bytes=0-1048575")
    block_ref = build_incompressible_block(16 * 1024 * 1024)
    ref_r1 = hashlib.sha256(block_ref[:1048576]).hexdigest()
    status_r2, len_r2, hash_r2, _ = download_once(host, port, use_tls, cafile, token, 16, "bytes=5242880-6291455")
    ref_r2 = hashlib.sha256(block_ref[5242880:6291456]).hexdigest()
    results["range_check"] = {
        "full_status": status_full,
        "full_bytes": len_full,
        "range1_status": status_r1,
        "range1_bytes": len_r1,
        "range1_sha256_match": hash_r1 == ref_r1,
        "range2_status": status_r2,
        "range2_bytes": len_r2,
        "range2_sha256_match": hash_r2 == ref_r2,
    }

    # 4. Single-stream Download (Server -> Client)
    st, nbytes, _, dt = download_once(host, port, use_tls, cafile, token, args.mb)
    results["download_1stream"] = {
        "status": st,
        "bytes": nbytes,
        "elapsed_s": round(dt, 3),
        "mbps": round((nbytes * 8 / 1_000_000) / dt, 2),
        "mbytes_per_s": round((nbytes / (1024 * 1024)) / dt, 2),
    }

    # 5. Multi-stream Download (Server -> Client)
    per_stream_mb = max(4, args.mb // args.streams)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.streams) as ex:
        futs = [ex.submit(download_once, host, port, use_tls, cafile, token, per_stream_mb) for _ in range(args.streams)]
        outs = [f.result() for f in futs]
    dt_multi = time.perf_counter() - t0
    total_dl = sum(o[1] for o in outs)
    results["download_multistream"] = {
        "streams": args.streams,
        "bytes": total_dl,
        "elapsed_s": round(dt_multi, 3),
        "mbps": round((total_dl * 8 / 1_000_000) / dt_multi, 2),
        "mbytes_per_s": round((total_dl / (1024 * 1024)) / dt_multi, 2),
    }

    # 6. Single-stream Upload (Client -> Server)
    st, nbytes, dt, srv_info = upload_once(host, port, use_tls, cafile, token, args.mb, block_ref)
    results["upload_1stream"] = {
        "status": st,
        "bytes": nbytes,
        "elapsed_s": round(dt, 3),
        "mbps": round((nbytes * 8 / 1_000_000) / dt, 2),
        "mbytes_per_s": round((nbytes / (1024 * 1024)) / dt, 2),
        "server_reported": srv_info,
    }

    # 7. Multi-stream Upload (Client -> Server)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.streams) as ex:
        futs = [ex.submit(upload_once, host, port, use_tls, cafile, token, per_stream_mb, block_ref) for _ in range(args.streams)]
        outs_u = [f.result() for f in futs]
    dt_multi_u = time.perf_counter() - t0
    total_ul = sum(o[1] for o in outs_u)
    results["upload_multistream"] = {
        "streams": args.streams,
        "bytes": total_ul,
        "elapsed_s": round(dt_multi_u, 3),
        "mbps": round((total_ul * 8 / 1_000_000) / dt_multi_u, 2),
        "mbytes_per_s": round((total_ul / (1024 * 1024)) / dt_multi_u, 2),
    }

    print(json.dumps(results, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="ModelVault Phase 1 LAN benchmark")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("server")
    sp.add_argument("--host", default="0.0.0.0")
    sp.add_argument("--port", type=int, default=18080)
    sp.add_argument("--token", default="")
    sp.add_argument("--cert", default="")
    sp.add_argument("--key", default="")

    cp = sub.add_parser("client")
    cp.add_argument("--target-host", required=True)
    cp.add_argument("--port", type=int, default=18080)
    cp.add_argument("--token", required=True)
    cp.add_argument("--tls", action="store_true")
    cp.add_argument("--cafile", default=None)
    cp.add_argument("--mb", type=int, default=64)
    cp.add_argument("--streams", type=int, default=4)
    cp.add_argument("--out", default="")

    args = parser.parse_args()
    if args.cmd == "server":
        run_server(args)
    else:
        run_client(args)


if __name__ == "__main__":
    main()
