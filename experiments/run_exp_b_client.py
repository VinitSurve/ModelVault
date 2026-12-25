#!/usr/bin/env python3
"""Experiment B client test & benchmark runner (calls Windows PC PoC server over HTTPS/TLS).

Verifies:
- Auth enforcement: missing key -> 401, invalid key -> 401, read-only key on inference/file -> 403, full key -> 200.
- Error handling: unknown model -> 404, unreachable port -> clean connection error.
- Incremental SSE streaming verification (measures timestamp deltas between consecutive token chunks).
- Controlled prompts (temperature=0, top_p=1, seed=42, max_tokens=128) across 3 consecutive runs.
"""

from __future__ import annotations

import argparse
import http.client
import json
import pathlib
import ssl
import time
from typing import Any


CONTROLLED_PROMPTS = [
    ("factual", "In two concise sentences, explain why TCP uses a three-way handshake."),
    ("structured", "List exactly 3 primary colors as a JSON array of lowercase strings. Output JSON only."),
    ("reasoning", "A server has 16 GB RAM and reserves 4 GB for the OS. How many 3 GB models can fit simultaneously? Answer with a brief calculation and final integer."),
]


def http_req(host: str, port: int, cafile: str, method: str, path: str, headers: dict[str, str] | None = None, body: bytes | None = None, timeout: float = 30.0) -> tuple[int, str, dict[str, str]]:
    ctx = ssl.create_default_context(cafile=cafile)
    conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=timeout)
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8", errors="replace")
    hdrs = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, raw, hdrs


def stream_chat(host: str, port: int, cafile: str, token: str, model_id: str, prompt: str) -> dict[str, Any]:
    ctx = ssl.create_default_context(cafile=cafile)
    payload = json.dumps({
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "top_p": 1.0,
        "seed": 42,
        "max_tokens": 128,
        "stream": True,
    }).encode("utf-8")
    conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=180.0)
    t0 = time.perf_counter()
    conn.request("POST", "/api/v1/inference/chat", body=payload, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    })
    resp = conn.getresponse()
    status = resp.status
    if status != 200:
        err = resp.read().decode("utf-8", errors="replace")
        conn.close()
        raise RuntimeError(f"Inference failed ({status}): {err}")

    ttft: float | None = None
    chunk_times: list[float] = []
    texts: list[str] = []
    timings: dict[str, Any] | None = None
    buf = b""
    while True:
        raw = resp.read(256)
        if not raw:
            break
        buf += raw
        while b"\n\n" in buf:
            frame, buf = buf.split(b"\n\n", 1)
            for line in frame.decode("utf-8", "replace").splitlines():
                if not line.startswith("data: "):
                    continue
                s = line[6:].strip()
                if s == "[DONE]":
                    continue
                try:
                    obj = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if "timings" in obj:
                    timings = obj["timings"]
                choices = obj.get("choices") or []
                if choices:
                    delta = (choices[0].get("delta") or {}).get("content") or ""
                    if delta:
                        now = time.perf_counter() - t0
                        if ttft is None:
                            ttft = now
                        chunk_times.append(round(now, 4))
                        texts.append(delta)
    total_s = time.perf_counter() - t0
    conn.close()
    spread_s = round(chunk_times[-1] - chunk_times[0], 4) if len(chunk_times) >= 2 else 0.0
    return {
        "status": status,
        "ttft_s": round(ttft, 4) if ttft is not None else None,
        "total_s": round(total_s, 4),
        "chunk_count": len(chunk_times),
        "stream_spread_s": spread_s,
        "incremental_streaming": len(chunk_times) >= 3 and spread_s > 0.05,
        "timings": timings,
        "output": "".join(texts),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-host", default="192.168.0.108")
    parser.add_argument("--server-port", type=int, default=18443)
    parser.add_argument("--model-id", default="qwen2.5-0.5b-instruct-q4_k_m")
    parser.add_argument("--full-key", required=True)
    parser.add_argument("--ro-key", required=True)
    parser.add_argument("--cafile", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    res: dict[str, Any] = {
        "target": f"https://{args.server_host}:{args.server_port}",
        "model_id": args.model_id,
    }

    # 1. Health & status
    st, raw, _ = http_req(args.server_host, args.server_port, args.cafile, "GET", "/api/v1/health")
    res["health"] = {"status": st, "body": json.loads(raw)}
    st, raw, _ = http_req(args.server_host, args.server_port, args.cafile, "GET", "/api/v1/status", {"Authorization": f"Bearer {args.full_key}"})
    res["status_endpoint"] = {"status": st, "body": json.loads(raw)}

    # 2. Auth matrix
    auth_checks = {}
    auth_checks["missing_key_models"] = http_req(args.server_host, args.server_port, args.cafile, "GET", "/api/v1/models")[0]
    auth_checks["invalid_key_models"] = http_req(args.server_host, args.server_port, args.cafile, "GET", "/api/v1/models", {"Authorization": "Bearer mv_invalid_key"})[0]
    auth_checks["ro_key_models_list"] = http_req(args.server_host, args.server_port, args.cafile, "GET", "/api/v1/models", {"Authorization": f"Bearer {args.ro_key}"})[0]
    auth_checks["ro_key_model_file_read"] = http_req(args.server_host, args.server_port, args.cafile, "HEAD", f"/api/v1/models/{args.model_id}/file", {"Authorization": f"Bearer {args.ro_key}"})[0]
    auth_checks["ro_key_inference"] = http_req(
        args.server_host, args.server_port, args.cafile, "POST", "/api/v1/inference/chat",
        {"Authorization": f"Bearer {args.ro_key}", "Content-Type": "application/json"},
        json.dumps({"model": args.model_id, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 4}).encode(),
    )[0]
    auth_checks["full_key_unknown_model"] = http_req(
        args.server_host, args.server_port, args.cafile, "POST", "/api/v1/inference/chat",
        {"Authorization": f"Bearer {args.full_key}", "Content-Type": "application/json"},
        json.dumps({"model": "does-not-exist", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 4}).encode(),
    )[0]
    res["auth_and_error_checks"] = auth_checks

    # 3. Unreachable port error handling
    try:
        http_req(args.server_host, 18999, args.cafile, "GET", "/api/v1/health", timeout=2.0)
        res["offline_check"] = {"error": "unexpectedly succeeded"}
    except OSError as exc:
        res["offline_check"] = {"handled_exception": type(exc).__name__, "message": str(exc)}

    # 4. Controlled inference runs (3 repeats × 3 prompts)
    runs = []
    for run_idx in range(1, 4):
        for label, prompt in CONTROLLED_PROMPTS:
            r = stream_chat(args.server_host, args.server_port, args.cafile, args.full_key, args.model_id, prompt)
            r["run"] = run_idx
            r["prompt_label"] = label
            runs.append(r)
    res["inference_runs"] = runs

    print(json.dumps(res, indent=2))
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
