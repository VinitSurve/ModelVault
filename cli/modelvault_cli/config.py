"""Non-secret client configuration and OS keychain credential storage (never stores plaintext keys on disk)."""

from __future__ import annotations

import json
import os
import pathlib
from dataclasses import asdict, dataclass

import keyring

KEYRING_SERVICE = "modelvault-cli"
KEYRING_ACCOUNT = "api_key"


def config_dir() -> pathlib.Path:
    env = os.environ.get("MODELVAULT_CONFIG_DIR")
    if env:
        return pathlib.Path(env)
    return pathlib.Path.home() / ".config" / "modelvault"


def config_path() -> pathlib.Path:
    return config_dir() / "config.json"


def runtime_state_path() -> pathlib.Path:
    return config_dir() / "mac_runtime_state.json"


@dataclass
class ClientConfig:
    server_url: str = ""
    ca_cert_path: str = ""
    default_mode: str = "auto"
    llama_server_bin: str = ""
    mac_local_port: int = 18091
    transfer_streams: int = 4
    ram_disk_multiplier: float = 2.4
    mac_memory_reserve_bytes: int = 2 * 1024**3
    connect_timeout_s: float = 3.0
    request_timeout_s: float = 120.0
    verify_tls: bool = True

    def save(self) -> pathlib.Path:
        p = config_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return p

    @classmethod
    def load(cls) -> "ClientConfig":
        p = config_path()
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        # Strip any accidental secret fields if a user hand-edited the file.
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in raw.items() if k in allowed})


def store_api_key(api_key: str) -> None:
    keyring.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, api_key)


def load_api_key() -> str:
    env = os.environ.get("MODELVAULT_API_KEY", "")
    if env:
        return env
    return keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT) or ""


def delete_api_key() -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
    except keyring.errors.PasswordDeleteError:
        pass
