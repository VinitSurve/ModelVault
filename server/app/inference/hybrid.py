"""Unified hybrid inference mode recommendation engine (never recommends unavailable modes)."""

from __future__ import annotations

from typing import Any

from app.inference.base import estimate_memory_bytes, format_bytes_human


def evaluate_modes(
    *,
    model_format: str,
    model_size_bytes: int,
    compatibility: list[dict[str, Any]],
    preference: str = "auto",
    context_size: int = 2048,
    mac_available_bytes: int | None = None,
    mac_pressure_free_pct: float | None = None,
    mac_runtime_available: bool = False,
    pc_online: bool = True,
    pc_available_bytes: int | None = None,
    pc_runtime_available: bool = False,
    pc_ram_reserve_bytes: int = 2 * 1024**3,
    mac_ram_reserve_bytes: int = 2 * 1024**3,
    mac_ram_disk_multiplier: float = 2.4,
    estimated_bandwidth_mbps: float | None = None,
) -> dict[str, Any]:
    compat_by_mode = {c["target_mode"]: c for c in compatibility}

    # --- Evaluate Mode A (Mac-local) ---
    mac_reasons: list[str] = []
    mac_est = estimate_memory_bytes(
        model_size_bytes=model_size_bytes,
        context_size=context_size,
        buffer_multiplier=mac_ram_disk_multiplier,
        runtime_overhead_bytes=256 * 1024 * 1024,
        safety_margin_bytes=mac_ram_reserve_bytes,
    )
    mac_compat = compat_by_mode.get("mac-local")
    mac_ok = True
    if not mac_compat or not mac_compat.get("is_supported"):
        mac_ok = False
        mac_reasons.append(mac_compat["notes"] if mac_compat else f"Format '{model_format}' is not supported on Mac-local runtime.")
    if not mac_runtime_available:
        mac_ok = False
        mac_reasons.append("Mac-local inference runtime is not reported as available.")
    if mac_available_bytes is None or mac_available_bytes <= 0:
        mac_ok = False
        mac_reasons.append("Mac available memory telemetry is unavailable; cannot verify safe memory budget.")
    elif mac_est.total_estimated_bytes > mac_available_bytes:
        mac_ok = False
        mac_reasons.append(
            f"Estimated peak memory ({format_bytes_human(mac_est.total_estimated_bytes)}, incl. RAM-disk buffering) exceeds Mac available memory ({format_bytes_human(mac_available_bytes)})."
        )
    if mac_pressure_free_pct is not None and mac_pressure_free_pct < 15.0:
        mac_ok = False
        mac_reasons.append(f"Mac memory pressure is critical ({mac_pressure_free_pct:.0f}% free).")

    est_transfer_s = None
    if estimated_bandwidth_mbps and estimated_bandwidth_mbps > 0:
        est_transfer_s = round((model_size_bytes * 8 / 1_000_000) / estimated_bandwidth_mbps, 1)

    # --- Evaluate Mode B (PC-remote) ---
    pc_reasons: list[str] = []
    pc_est = estimate_memory_bytes(
        model_size_bytes=model_size_bytes,
        context_size=context_size,
        buffer_multiplier=1.25,
        runtime_overhead_bytes=256 * 1024 * 1024,
        safety_margin_bytes=pc_ram_reserve_bytes,
    )
    pc_compat = compat_by_mode.get("pc-remote")
    pc_ok = True
    if not pc_online:
        pc_ok = False
        pc_reasons.append("Windows PC central server is offline or unreachable.")
    if not pc_compat or not pc_compat.get("is_supported"):
        pc_ok = False
        pc_reasons.append(pc_compat["notes"] if pc_compat else f"Format '{model_format}' is not supported on Windows CPU runtime.")
    if pc_online and not pc_runtime_available:
        pc_ok = False
        pc_reasons.append("Windows CPU llama-server binary is not available on the server.")
    if pc_online:
        if pc_available_bytes is None or pc_available_bytes <= 0:
            pc_ok = False
            pc_reasons.append("Windows available RAM telemetry is unavailable; cannot verify safe memory budget.")
        elif pc_est.total_estimated_bytes > pc_available_bytes:
            pc_ok = False
            pc_reasons.append(
                f"Estimated RAM ({format_bytes_human(pc_est.total_estimated_bytes)}) exceeds Windows available RAM ({format_bytes_human(pc_available_bytes)})."
            )

    # --- Select recommendation (never pick unavailable mode) ---
    recommended: str | None = None
    explanation: str
    if preference == "mac-local":
        if mac_ok:
            recommended = "mac-local"
            explanation = "Mac-local selected manually: model format is compatible and within the Mac memory budget."
        else:
            recommended = None
            explanation = f"Mac-local unavailable: {' '.join(mac_reasons)}"
    elif preference == "pc-remote":
        if pc_ok:
            recommended = "pc-remote"
            explanation = "Windows PC remote selected manually: server online, format compatible, and sufficient RAM."
        else:
            recommended = None
            explanation = f"Windows PC remote unavailable: {' '.join(pc_reasons)}"
    else:
        if mac_ok and pc_ok:
            # Prefer Mac M5 for speed unless cold transfer would be extremely long (> 5 min) for casual queries.
            if est_transfer_s is not None and est_transfer_s > 300:
                recommended = "pc-remote"
                explanation = (
                    f"Windows PC remote recommended: estimated LAN transfer for Mac-local is ~{est_transfer_s:.0f} s, "
                    "while PC-remote can load locally without waiting for network transfer."
                )
            else:
                recommended = "mac-local"
                explanation = (
                    "Mac-local recommended: compatible model, sufficient unified memory budget, and Apple M5 Metal "
                    "runtime delivers significantly higher token speed than Windows CPU."
                )
        elif mac_ok:
            recommended = "mac-local"
            explanation = f"Mac-local recommended (PC-remote unavailable: {' '.join(pc_reasons)})"
        elif pc_ok:
            recommended = "pc-remote"
            explanation = f"Windows PC remote recommended (Mac-local unavailable: {' '.join(mac_reasons)})"
        else:
            recommended = None
            explanation = "Neither inference mode can safely run this model right now."

    return {
        "preference": preference,
        "recommended_mode": recommended,
        "explanation": explanation,
        "modes": {
            "mac-local": {
                "available": mac_ok,
                "runtime": mac_compat["runtime"] if mac_compat else None,
                "estimated_memory_bytes": mac_est.total_estimated_bytes,
                "estimated_transfer_s": est_transfer_s,
                "unavailable_reasons": mac_reasons,
            },
            "pc-remote": {
                "available": pc_ok,
                "runtime": pc_compat["runtime"] if pc_compat else None,
                "estimated_memory_bytes": pc_est.total_estimated_bytes,
                "unavailable_reasons": pc_reasons,
            },
        },
    }
