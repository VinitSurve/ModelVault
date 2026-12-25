"""Security, devices, projects, and API key schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DeviceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    platform: str = Field(..., min_length=1, max_length=64)
    arch: str = Field(default="", max_length=64)
    memory_bytes: int | None = Field(default=None, ge=0)


class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(default="", max_length=128)
    device_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    scopes: list[str] = Field(..., min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ApiKeyRotateRequest(BaseModel):
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    revoke_previous: bool = True
