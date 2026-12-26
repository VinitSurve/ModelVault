"""Verify importing app.main has no database or storage filesystem side effects."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys


def test_importing_app_main_creates_no_db_or_dirs(tmp_path: pathlib.Path):
    env = {k: v for k, v in os.environ.items() if k not in ("MODELVAULT_DB_PATH", "MODELVAULT_STORAGE_DIR")}
    server_root = str(pathlib.Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = server_root
    subprocess.check_call(
        [sys.executable, "-c", "import app.main; assert callable(app.main.create_app); assert not hasattr(app.main, 'app')"],
        cwd=str(tmp_path),
        env=env,
    )
    assert list(tmp_path.iterdir()) == [], f"Unexpected side-effect files created: {list(tmp_path.iterdir())}"
