"""Authenticated HTTPS client for the ModelVault Windows central server."""

from __future__ import annotations

import json
import ssl
from typing import Any, Iterator

import httpx

from modelvault_cli.config import ClientConfig, load_api_key


class ModelVaultClientError(Exception):
    def __init__(self, code: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class ModelVaultClient:
    def __init__(self, cfg: ClientConfig, api_key: str | None = None):
        self.cfg = cfg
        self.api_key = api_key if api_key is not None else load_api_key()
        if not cfg.server_url:
            raise ModelVaultClientError("not_configured", "Server URL not configured. Run `modelvault server connect`.")
        self.base_url = cfg.server_url.rstrip("/")

    def _ssl_verify(self) -> bool | str | ssl.SSLContext:
        if not self.cfg.verify_tls:
            return False
        if self.cfg.ca_cert_path:
            return self.cfg.ca_cert_path
        return True

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h: dict[str, str] = {}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        if extra:
            h.update(extra)
        return h

    def _handle_response(self, resp: httpx.Response) -> Any:
        if 200 <= resp.status_code < 300:
            if not resp.content:
                return {}
            return resp.json()
        try:
            payload = resp.json()
            err = payload.get("error") or payload.get("detail", {}).get("error") or {}
            raise ModelVaultClientError(
                err.get("code", f"http_{resp.status_code}"),
                err.get("message", resp.text),
                status_code=resp.status_code,
            )
        except (json.JSONDecodeError, AttributeError):
            raise ModelVaultClientError(f"http_{resp.status_code}", resp.text, status_code=resp.status_code)

    def _timeout(self, read: float | None = None) -> httpx.Timeout:
        return httpx.Timeout(read or self.cfg.request_timeout_s, connect=self.cfg.connect_timeout_s)

    def request(self, method: str, path: str, *, json_body: dict[str, Any] | None = None, params: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
        try:
            with httpx.Client(base_url=self.base_url, verify=self._ssl_verify(), timeout=self._timeout(timeout)) as client:
                resp = client.request(method, path, headers=self._headers(), json=json_body, params=params)
        except httpx.ConnectError as exc:
            raise ModelVaultClientError("server_offline", f"Cannot reach ModelVault server at {self.base_url}: {exc}") from exc
        except httpx.TimeoutException as exc:
            raise ModelVaultClientError("timeout", f"Timed out connecting to ModelVault server at {self.base_url}: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ModelVaultClientError("network_error", str(exc)) from exc
        return self._handle_response(resp)

    def health(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/health", timeout=self.cfg.connect_timeout_s)

    def status(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/status")

    def list_models(self, **params: Any) -> dict[str, Any]:
        return self.request("GET", "/api/v1/models", params={k: v for k, v in params.items() if v})

    def get_model(self, model_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/models/{model_id}")

    def register_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/api/v1/models", json_body=payload)

    def verify_model(self, model_id: str) -> dict[str, Any]:
        return self.request("POST", f"/api/v1/models/{model_id}/verify", timeout=600.0)

    def delete_model(self, model_id: str, delete_files: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.request("DELETE", f"/api/v1/models/{model_id}", json_body={"delete_files": delete_files, "confirm": confirm})

    def recommend_modes(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/api/v1/inference/modes", json_body=payload)

    def load_remote(self, model_id: str, context_size: int | None = None, threads: int | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"model_id": model_id}
        if context_size:
            body["context_size"] = context_size
        if threads:
            body["threads"] = threads
        return self.request("POST", "/api/v1/inference/load", json_body=body, timeout=180.0)

    def unload_remote(self) -> dict[str, Any]:
        return self.request("POST", "/api/v1/inference/unload")

    def remote_chat_stream(self, payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
        body = {**payload, "stream": True}
        try:
            with httpx.Client(base_url=self.base_url, verify=self._ssl_verify(), timeout=self._timeout(300.0)) as client:
                with client.stream("POST", "/api/v1/inference/chat", headers=self._headers(), json=body) as resp:
                    if resp.status_code != 200:
                        resp.read()
                        self._handle_response(resp)
                    for line in resp.iter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data = line[6:].strip()
                        if data == "[DONE]":
                            break
                        yield json.loads(data)
        except httpx.ConnectError as exc:
            raise ModelVaultClientError("server_offline", f"Windows server disconnected: {exc}") from exc

    def list_devices(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/devices")

    def register_device(self, name: str, platform: str, arch: str = "", memory_bytes: int | None = None) -> dict[str, Any]:
        return self.request("POST", "/api/v1/devices", json_body={"name": name, "platform": platform, "arch": arch, "memory_bytes": memory_bytes})

    def revoke_device(self, device_id: str) -> dict[str, Any]:
        return self.request("POST", f"/api/v1/devices/{device_id}/revoke")

    def list_projects(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/projects")

    def create_project(self, name: str, description: str = "") -> dict[str, Any]:
        return self.request("POST", "/api/v1/projects", json_body={"name": name, "description": description})

    def list_keys(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/keys")

    def create_key(self, device_id: str, project_id: str, scopes: list[str], name: str = "", expires_in_days: int | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"device_id": device_id, "project_id": project_id, "scopes": scopes, "name": name}
        if expires_in_days is not None:
            body["expires_in_days"] = expires_in_days
        return self.request("POST", "/api/v1/keys", json_body=body)

    def rotate_key(self, key_id: str, revoke_previous: bool = True) -> dict[str, Any]:
        return self.request("POST", f"/api/v1/keys/{key_id}/rotate", json_body={"revoke_previous": revoke_previous})

    def revoke_key(self, key_id: str) -> dict[str, Any]:
        return self.request("POST", f"/api/v1/keys/{key_id}/revoke")

    def list_audit(self, limit: int = 50) -> dict[str, Any]:
        return self.request("GET", "/api/v1/audit", params={"limit": limit})
