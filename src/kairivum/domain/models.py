"""Domain models for Kairivum countdown sessions and snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class TimerState(str, Enum):
    """Explicit timer state machine states."""

    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    STOPPED = "stopped"


class SessionOutcome(str, Enum):
    """Terminal outcomes that finalize a session."""

    COMPLETED = "completed"
    STOPPED = "stopped"


@dataclass(frozen=True)
class SessionConfig:
    """Immutable configuration captured when a countdown session starts."""

    session_id: str
    configured_duration_seconds: int
    configured_duration_ns: int
    task_name: str
    started_at_utc: datetime


@dataclass(frozen=True)
class TerminalEvent:
    """One-shot terminal event emitted at most once per session ID."""

    session_id: str
    outcome: SessionOutcome
    configured_duration_seconds: int
    active_elapsed_ns: int
    remaining_ns: int
    task_name: str
    started_at_utc: datetime
    ended_at_utc: datetime


@dataclass(frozen=True)
class TimerSnapshot:
    """Immutable timer view state published to all observing views."""

    state: TimerState
    session_id: str | None
    configured_seconds: int
    remaining_ns: int
    displayed_remaining_seconds: int
    active_elapsed_ns: int
    task_name: str
    formatted_remaining: str
    status_message: str = ""
    is_error: bool = False


@dataclass(frozen=True)
class EngineResult:
    """Result of a timer engine command or tick."""

    snapshot: TimerSnapshot
    terminal_event: TerminalEvent | None = None
