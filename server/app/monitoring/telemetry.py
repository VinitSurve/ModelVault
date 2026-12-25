"""Real OS telemetry collected via psutil and stdlib (never fabricated)."""

from __future__ import annotations

import pathlib
import platform
import shutil
from typing import Any

import psutil


def collect_system_telemetry(storage_dir: pathlib.Path) -> dict[str, Any]:
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    cpu_pct = psutil.cpu_percent(interval=None)
    disk_target = storage_dir if storage_dir.exists() else storage_dir.parent
    try:
        usage = shutil.disk_usage(disk_target)
        disk = {
            "path": str(storage_dir),
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
        }
    except OSError:
        disk = {"path": str(storage_dir), "total_bytes": 0, "used_bytes": 0, "free_bytes": 0}

    return {
        "hostname": platform.node(),
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "cpu_physical_cores": psutil.cpu_count(logical=False),
        "cpu_logical_cores": psutil.cpu_count(logical=True),
        "cpu_percent": cpu_pct,
        "memory": {
            "total_bytes": vm.total,
            "available_bytes": vm.available,
            "used_bytes": vm.used,
            "percent": vm.percent,
        },
        "swap": {
            "total_bytes": swap.total,
            "used_bytes": swap.used,
            "free_bytes": swap.free,
            "percent": swap.percent,
        },
        "storage": disk,
    }
