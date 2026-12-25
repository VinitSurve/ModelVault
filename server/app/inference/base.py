"""Shared memory estimation and runtime adapter types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class MemoryEstimate:
    model_size_bytes: int
    kv_cache_bytes: int
    runtime_overhead_bytes: int
    buffer_multiplier: float
    safety_margin_bytes: int
    total_estimated_bytes: int


def estimate_memory_bytes(
    *,
    model_size_bytes: int,
    context_size: int = 2048,
    buffer_multiplier: float = 1.25,
    runtime_overhead_bytes: int = 256 * 1024 * 1024,
    safety_margin_bytes: int = 512 * 1024 * 1024,
) -> MemoryEstimate:
    """Estimate memory footprint conservatively (KV cache heuristic scales with context)."""
    # Conservative ~64 KiB/token KV overhead heuristic for small/medium quantized models.
    kv_bytes = max(64 * 1024 * 1024, context_size * 64 * 1024)
    total = int(model_size_bytes * buffer_multiplier) + kv_bytes + runtime_overhead_bytes + safety_margin_bytes
    return MemoryEstimate(
        model_size_bytes=model_size_bytes,
        kv_cache_bytes=kv_bytes,
        runtime_overhead_bytes=runtime_overhead_bytes,
        buffer_multiplier=buffer_multiplier,
        safety_margin_bytes=safety_margin_bytes,
        total_estimated_bytes=total,
    )


def format_bytes_human(num: int) -> str:
    val = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(val) < 1024.0 or unit == "TiB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.2f} TiB"
