"""SQLite database management, WAL mode, explicit migrations, integrity check, and backups."""

from __future__ import annotations

import pathlib
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app.core.ids import utc_now_iso


class Database:
    def __init__(self, db_path: pathlib.Path, migrations_dir: pathlib.Path):
        self.db_path = db_path
        self.migrations_dir = migrations_dir

    def connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    def migrate(self) -> list[str]:
        applied: list[str] = []
        sql_files = sorted(self.migrations_dir.glob("*.sql"))
        with self.session() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL);"
            )
            existing = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations;").fetchall()
            }
            for sql_file in sql_files:
                version = sql_file.stem
                if version in existing:
                    continue
                script = sql_file.read_text(encoding="utf-8")
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    # Execute statements manually inside the transaction (executescript auto-commits in sqlite3).
                    for stmt in _split_sql_statements(script):
                        conn.execute(stmt)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?);",
                        (version, utc_now_iso()),
                    )
                    conn.execute("COMMIT;")
                    applied.append(version)
                except Exception:
                    conn.execute("ROLLBACK;")
                    raise
        return applied

    def integrity_check(self) -> tuple[bool, str]:
        with self.session() as conn:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            msg = str(row[0]) if row else "unknown"
            return (msg == "ok", msg)

    def backup_to(self, dest_path: pathlib.Path) -> pathlib.Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with self.session() as src:
            dst = sqlite3.connect(str(dest_path))
            try:
                src.backup(dst)
            finally:
                dst.close()
        return dest_path


def _split_sql_statements(script: str) -> list[str]:
    statements: list[str] = []
    buf: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
    if buf:
        leftover = "\n".join(buf).strip()
        if leftover:
            statements.append(leftover)
    return statements
