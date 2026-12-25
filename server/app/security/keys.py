"""Cryptographic API key generation, hashing, verification, and scopes."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Iterable

ALL_SCOPES: frozenset[str] = frozenset({
    "status:read",
    "models:list",
    "models:read",
    "models:manage",
    "inference:run",
    "keys:manage",
    "audit:read",
})

DEFAULT_MAC_SCOPES: tuple[str, ...] = (
    "status:read",
    "models:list",
    "models:read",
    "inference:run",
)


def validate_scopes(scopes: Iterable[str]) -> list[str]:
    clean = sorted({s.strip() for s in scopes if s and s.strip()})
    if not clean:
        raise ValueError("At least one scope is required.")
    unknown = set(clean) - ALL_SCOPES
    if unknown:
        raise ValueError(f"Unknown scope(s): {', '.join(sorted(unknown))}")
    return clean


def generate_api_key(env: str = "live") -> tuple[str, str]:
    """Return (plaintext_key, lookup_prefix). Caller displays plaintext exactly once."""
    tag = "live" if env == "production" else "live"
    prefix = f"mv_{tag}_{secrets.token_hex(4)}"
    secret = secrets.token_urlsafe(32)
    return f"{prefix}_{secret}", prefix


def extract_prefix(plaintext_key: str) -> str | None:
    parts = plaintext_key.split("_", 3)
    if len(parts) < 4 or parts[0] != "mv":
        return None
    return "_".join(parts[:3])


def hash_api_key(plaintext_key: str, pepper: str = "") -> str:
    """Compute HMAC-SHA-256 (with pepper if configured, otherwise keyed with fixed domain label)."""
    key_bytes = pepper.encode("utf-8") if pepper else b"ModelVault-API-Key-v1"
    return hmac.new(key_bytes, plaintext_key.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_api_key(plaintext_key: str, stored_hash: str, pepper: str = "") -> bool:
    candidate = hash_api_key(plaintext_key, pepper=pepper)
    return hmac.compare_digest(candidate, stored_hash)
