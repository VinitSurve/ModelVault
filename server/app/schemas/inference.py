"""Inference request schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LoadModelRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    version_id: str | None = None
    context_size: int | None = Field(default=None, ge=128, le=32768)
    threads: int | None = Field(default=None, ge=1, le=64)


class ChatRequest(BaseModel):
    model_id: str | None = None
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, gt=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=0, le=1000)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    seed: int | None = None
    stop: list[str] | None = None
    stream: bool = True


class CompletionRequest(BaseModel):
    model_id: str | None = None
    prompt: str = Field(..., min_length=1)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, gt=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=0, le=1000)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    seed: int | None = None
    stop: list[str] | None = None
    stream: bool = True


class ModeRecommendRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    version_id: str | None = None
    preference: Literal["auto", "mac-local", "pc-remote"] = "auto"
    mac_available_bytes: int | None = Field(default=None, ge=0)
    mac_pressure_free_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    mac_runtime_available: bool = False
    estimated_bandwidth_mbps: float | None = Field(default=None, gt=0.0)
    context_size: int = Field(default=2048, ge=128, le=32768)
