"""One-shot TLS-pinned helper to register a model/device and hand off a scoped API key.

Reads the Windows admin key from OS Credential Manager (never printed), calls the
local ModelVault HTTPS API, and serves the newly issued scoped key EXACTLY ONCE
over TLS (using the server's existing cert/key) to a client presenting a matching
one-time pairing token. Exits immediately after one successful handoff or timeout.
"""

from __future__ import annotations

import argparse
import hmac
import http.server
import json
import os
import pathlib
import ssl
import sys
import threading
import urllib.error
import urllib.request

import keyring

KEYRING_ADMIN_SERVICE = "modelvault-server-admin"


def _api_call(base_url: str, ca_cert: str, admin_key: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    ctx = ssl.create_default_context(cafile=ca_cert)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {admin_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _get_or_create_device(base_url: str, ca_cert: str, admin_key: str, name: str, platform: str, arch: str, mem_bytes: int) -> dict:
    code, res = _api_call(base_url, ca_cert, admin_key, "GET", "/api/v1/devices")
    if code == 200:
        for d in res.get("items", []):
            if d["name"] == name and d["status"] == "active":
                return d
    code, res = _api_call(
        base_url,
        ca_cert,
        admin_key,
        "POST",
        "/api/v1/devices",
        {"name": name, "platform": platform, "arch": arch, "memory_bytes": mem_bytes},
    )
    if code not in (200, 201):
        raise RuntimeError(f"Failed to register device '{name}': HTTP {code} {res}")
    return res


def _get_project(base_url: str, ca_cert: str, admin_key: str, project_name: str) -> dict:
    code, res = _api_call(base_url, ca_cert, admin_key, "GET", "/api/v1/projects")
    if code != 200:
        raise RuntimeError(f"Failed to list projects: HTTP {code}")
    for p in res.get("items", []):
        if p["name"] == project_name:
            return p
    code, res = _api_call(
        base_url,
        ca_cert,
        admin_key,
        "POST",
        "/api/v1/projects",
        {"name": project_name, "description": "ModelVault project"},
    )
    if code not in (200, 201):
        raise RuntimeError(f"Failed to create project '{project_name}': HTTP {code}")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="One-shot TLS-pinned scoped-key pairing handoff")
    ap.add_argument("--server-url", required=True)
    ap.add_argument("--ca-cert", required=True)
    ap.add_argument("--tls-key", required=True)
    ap.add_argument("--admin-account", required=True, help="Keyring account, e.g. windows-admin:mv_live_...")
    ap.add_argument("--device-name", required=True)
    ap.add_argument("--platform", default="macos")
    ap.add_argument("--arch", default="arm64")
    ap.add_argument("--memory-bytes", type=int, default=17179869184)
    ap.add_argument("--project-name", default="personal")
    ap.add_argument("--key-name", required=True)
    ap.add_argument("--scopes", required=True, help="Comma-separated scopes")
    ap.add_argument("--expires-days", type=int, default=30)
    ap.add_argument("--bind-host", default="0.0.0.0")
    ap.add_argument("--bind-port", type=int, default=18444)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--register-slug", default="")
    ap.add_argument("--register-name", default="")
    ap.add_argument("--register-path", default="")
    ap.add_argument("--pair-token-file", default="", help="Optional file containing one-time pairing token (deleted after read)")
    args = ap.parse_args()

    pair_token = os.environ.get("MODELVAULT_PAIR_TOKEN", "").strip()
    if not pair_token and args.pair_token_file:
        tf = pathlib.Path(args.pair_token_file)
        pair_token = tf.read_text(encoding="ascii").strip()
        tf.unlink(missing_ok=True)
    if not pair_token:
        pair_token = sys.stdin.readline().strip()
    if len(pair_token) < 16:
        raise SystemExit("ERROR: Pairing token must be at least 16 characters.")

    admin_key = keyring.get_password(KEYRING_ADMIN_SERVICE, args.admin_account)
    if not admin_key:
        raise SystemExit(f"ERROR: No key found in keyring service={KEYRING_ADMIN_SERVICE} account={args.admin_account}")

    if args.register_slug and args.register_path:
        code, res = _api_call(args.server_url, args.ca_cert, admin_key, "GET", "/api/v1/models")
        exists = any(m["slug"] == args.register_slug for m in res.get("items", [])) if code == 200 else False
        if not exists:
            code, reg = _api_call(
                args.server_url,
                args.ca_cert,
                admin_key,
                "POST",
                "/api/v1/models",
                {
                    "slug": args.register_slug,
                    "display_name": args.register_name or args.register_slug,
                    "version_tag": "v1",
                    "source_provider": "qwen",
                    "description": "Local GGUF test model in managed storage",
                    "files": [{"relative_path": args.register_path, "role": "weights"}],
                },
            )
            if code not in (200, 201):
                raise RuntimeError(f"Model registration failed: HTTP {code} {reg}")
            print(json.dumps({"model_registered": reg["slug"], "id": reg["id"]}))
        else:
            print(json.dumps({"model_already_registered": args.register_slug}))

    dev = _get_or_create_device(args.server_url, args.ca_cert, admin_key, args.device_name, args.platform, args.arch, args.memory_bytes)
    proj = _get_project(args.server_url, args.ca_cert, admin_key, args.project_name)
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]

    code, created = _api_call(
        args.server_url,
        args.ca_cert,
        admin_key,
        "POST",
        "/api/v1/keys",
        {
            "device_id": dev["id"],
            "project_id": proj["id"],
            "name": args.key_name,
            "scopes": scopes,
            "expires_in_days": args.expires_days,
        },
    )
    if code not in (200, 201):
        raise RuntimeError(f"Failed to create scoped key: HTTP {code} {created}")

    plaintext = created.pop("plaintext_key")
    print(json.dumps({"key_created_prefix": created["prefix"], "device": dev["name"], "scopes": created["scopes"], "expires_at": created["expires_at"]}))
    print(f"Serving one-shot TLS handoff on https://{args.bind_host}:{args.bind_port}/pair (timeout {args.timeout}s)...", flush=True)

    done = threading.Event()
    expected_auth = f"Bearer {pair_token}"

    class _Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *a) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path != "/pair":
                self.send_response(404)
                self.end_headers()
                return
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth, expected_auth):
                self.send_response(401)
                self.end_headers()
                return
            payload = json.dumps({"prefix": created["prefix"], "plaintext_key": plaintext}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            done.set()

    httpd = http.server.HTTPServer((args.bind_host, args.bind_port), _Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=args.ca_cert, keyfile=args.tls_key)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    httpd.timeout = 1.0

    import time

    deadline = time.monotonic() + args.timeout
    try:
        while not done.is_set() and time.monotonic() < deadline:
            httpd.handle_request()
    finally:
        httpd.server_close()
        plaintext = ""

    if done.is_set():
        print(json.dumps({"handoff": "completed", "prefix": created["prefix"]}), flush=True)
    else:
        # Revoke unclaimed key so it cannot linger unused.
        _api_call(args.server_url, args.ca_cert, admin_key, "POST", f"/api/v1/keys/{created['id']}/revoke", {})
        print(json.dumps({"handoff": "timed_out_and_revoked", "prefix": created["prefix"]}), flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
