"""Model registry request and response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelFileInput(BaseModel):
    relative_path: str = Field(..., min_length=1, max_length=512)
    role: Literal["weights", "config", "tokenizer", "adapter", "other"] = "weights"


class ModelRegisterRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9._\-]*$")
    display_name: str = Field(..., min_length=1, max_length=200)
    version_tag: str = Field(default="v1", min_length=1, max_length=64)
    source_provider: str = Field(default="local", max_length=128)
    source_ref: str = Field(default="", max_length=512)
    license: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=2000)
    format: Literal["auto", "gguf", "safetensors", "mlx", "other"] = "auto"
    quantization: str = Field(default="", max_length=64)
    architecture: str = Field(default="", max_length=128)
    parameter_count: int | None = Field(default=None, ge=0)
    context_length: int | None = Field(default=None, ge=1)
    files: list[ModelFileInput] = Field(..., min_length=1)


class ModelVersionAddRequest(BaseModel):
    version_tag: str = Field(..., min_length=1, max_length=64)
    format: Literal["auto", "gguf", "safetensors", "mlx", "other"] = "auto"
    quantization: str = Field(default="", max_length=64)
    architecture: str = Field(default="", max_length=128)
    parameter_count: int | None = Field(default=None, ge=0)
    context_length: int | None = Field(default=None, ge=1)
    files: list[ModelFileInput] = Field(..., min_length=1)


class ModelUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    source_provider: str | None = Field(default=None, max_length=128)
    source_ref: str | None = Field(default=None, max_length=512)
    license: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class ModelDeleteRequest(BaseModel):
    delete_files: bool = False
    confirm: bool = False
