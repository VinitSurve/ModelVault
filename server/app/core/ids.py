"""Opaque ID and UTC timestamp helpers."""

from __future__ import annotations

import datetime
import uuid


def new_id() -> str:
    return str(uuid.uuid4())


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
