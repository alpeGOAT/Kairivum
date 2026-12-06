"""Transactional SQLite repository for finalized work sessions."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kairivum.domain.models import SessionOutcome, TerminalEvent
from kairivum.infrastructure.database import (
    StorageError,
    default_database_path,
    initialize_database,
    open_connection,
)


@dataclass(frozen=True)
class SessionRecord:
    """Persisted finalized countdown session."""

    session_id: str
    task_name: str | None
    started_at_utc: datetime
    ended_at_utc: datetime
    planned_duration_seconds: int
    active_duration_ms: int
    outcome: SessionOutcome


def _to_iso_utc(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return utc_dt.isoformat()


def _from_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SessionRepository:
    """Parameterized, transactional SQLite store for finalized sessions."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path: Path | str = db_path if db_path is not None else default_database_path()
        self._conn = open_connection(self._db_path)
        self._schema_version = initialize_database(self._conn)

    @property
    def db_path(self) -> Path | str:
        return self._db_path

    @property
    def schema_version(self) -> int:
        return self._schema_version

    def close(self) -> None:
        self._conn.close()

    def save_terminal_event(self, event: TerminalEvent) -> bool:
        """Persist a finalized session once (idempotent on ``session_id``).

        Returns ``True`` if a new row was inserted, ``False`` if ``session_id``
        already existed.
        """
        task_name = event.task_name if event.task_name else None
        active_ms = max(0, event.active_elapsed_ns // 1_000_000)

        try:
            with self._conn:
                cursor = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO sessions (
                        session_id,
                        task_name,
                        started_at_utc,
                        ended_at_utc,
                        planned_duration_seconds,
                        active_duration_ms,
                        outcome
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.session_id,
                        task_name,
                        _to_iso_utc(event.started_at_utc),
                        _to_iso_utc(event.ended_at_utc),
                        int(event.configured_duration_seconds),
                        int(active_ms),
                        event.outcome.value,
                    ),
                )
            return cursor.rowcount == 1
        except sqlite3.Error as exc:
            raise StorageError(f"Failed to save session history: {exc}") from exc

    def list_sessions(self) -> list[SessionRecord]:
        """Return all stored sessions ordered newest-first by ``ended_at_utc``."""
        try:
            rows = self._conn.execute(
                """
                SELECT
                    session_id,
                    task_name,
                    started_at_utc,
                    ended_at_utc,
                    planned_duration_seconds,
                    active_duration_ms,
                    outcome
                FROM sessions
                ORDER BY ended_at_utc DESC, rowid DESC
                """
            ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"Failed to read session history: {exc}") from exc

        return [
            SessionRecord(
                session_id=str(row["session_id"]),
                task_name=str(row["task_name"]) if row["task_name"] is not None else None,
                started_at_utc=_from_iso_utc(str(row["started_at_utc"])),
                ended_at_utc=_from_iso_utc(str(row["ended_at_utc"])),
                planned_duration_seconds=int(row["planned_duration_seconds"]),
                active_duration_ms=int(row["active_duration_ms"]),
                outcome=SessionOutcome(str(row["outcome"])),
            )
            for row in rows
        ]

    def delete_session(self, session_id: str) -> bool:
        """Delete one stored session by ``session_id``."""
        try:
            with self._conn:
                cursor = self._conn.execute(
                    "DELETE FROM sessions WHERE session_id = ?",
                    (session_id,),
                )
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            raise StorageError(f"Failed to delete session: {exc}") from exc

    def clear_all(self) -> int:
        """Delete all stored sessions and return the number of deleted rows."""
        try:
            with self._conn:
                cursor = self._conn.execute("DELETE FROM sessions")
            return int(cursor.rowcount)
        except sqlite3.Error as exc:
            raise StorageError(f"Failed to clear session history: {exc}") from exc
