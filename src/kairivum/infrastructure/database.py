"""Local SQLite database path resolution and schema migration management."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QStandardPaths

CURRENT_SCHEMA_VERSION = 1


class StorageError(RuntimeError):
    """Raised when a local SQLite operation fails."""


def default_database_path() -> Path:
    """Return the per-user Windows application-data SQLite path (never in source/exe dir)."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    data_dir = Path(base) if base else (Path.home() / ".kairivum")
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "kairivum.db"


def open_connection(db_path: Path | str) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and safe defaults."""
    try:
        path_str = str(db_path)
        if path_str != ":memory:":
            Path(path_str).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path_str)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if path_str != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn
    except sqlite3.Error as exc:
        raise StorageError(f"Could not open local history database: {exc}") from exc


def initialize_database(conn: sqlite3.Connection) -> int:
    """Create or migrate the Kairivum SQLite schema and return current schema_version."""
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    schema_version INTEGER NOT NULL
                )
                """
            )
            row = conn.execute(
                "SELECT schema_version FROM schema_meta WHERE id = 1"
            ).fetchone()
            version = int(row["schema_version"]) if row is not None else 0

            if version < 1:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sessions (
                        session_id TEXT PRIMARY KEY,
                        task_name TEXT,
                        started_at_utc TEXT NOT NULL,
                        ended_at_utc TEXT NOT NULL,
                        planned_duration_seconds INTEGER NOT NULL CHECK (planned_duration_seconds > 0),
                        active_duration_ms INTEGER NOT NULL CHECK (active_duration_ms >= 0),
                        outcome TEXT NOT NULL CHECK (outcome IN ('completed', 'stopped'))
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_sessions_ended_at_utc
                    ON sessions (ended_at_utc DESC)
                    """
                )
                conn.execute(
                    """
                    INSERT INTO schema_meta (id, schema_version)
                    VALUES (1, ?)
                    ON CONFLICT(id) DO UPDATE SET schema_version = excluded.schema_version
                    """,
                    (CURRENT_SCHEMA_VERSION,),
                )
                version = CURRENT_SCHEMA_VERSION

        return version
    except sqlite3.Error as exc:
        raise StorageError(f"Could not initialize local history schema: {exc}") from exc
