"""Deterministic, Qt-independent countdown timer engine.

Implements the monotonic elapsed-time model and the provisional state-machine
baseline defined in ``docs/timer.md``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from kairivum.domain.clock import Clock
from kairivum.domain.formatting import (
    MAX_DURATION_SECONDS,
    NS_PER_SECOND,
    ceil_remaining_seconds,
    format_remaining,
)
from kairivum.domain.models import (
    EngineResult,
    SessionConfig,
    SessionOutcome,
    TerminalEvent,
    TimerSnapshot,
    TimerState,
)


class TimerEngine:
    """Single source of truth for countdown state and monotonic elapsed time."""

    def __init__(
        self,
        clock: Clock,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._clock = clock
        self._id_factory = id_factory if id_factory is not None else (lambda: uuid.uuid4().hex)

        self._state: TimerState = TimerState.IDLE
        self._config: SessionConfig | None = None
        self._last_configured_seconds: int = 0
        self._last_task_name: str = ""
        self._anchor_ns: int | None = None
        self._elapsed_before_anchor_ns: int = 0
        self._finalized_session_ids: set[str] = set()

    @property
    def state(self) -> TimerState:
        return self._state

    @property
    def current_config(self) -> SessionConfig | None:
        return self._config

    def snapshot(self) -> TimerSnapshot:
        """Return a snapshot at the current monotonic clock without mutating state."""
        now_ns = self._clock.monotonic_ns()
        return self._build_snapshot(now_ns)

    def tick(self) -> EngineResult:
        """Advance/settle running state at the current monotonic clock."""
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)
        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def start(self, duration_seconds: int, task_name: str = "") -> EngineResult:
        """Start a new countdown session if not currently running or paused."""
        if not isinstance(duration_seconds, int) or isinstance(duration_seconds, bool) or duration_seconds <= 0:
            raise ValueError("Duration must be a positive whole number of seconds.")
        if duration_seconds > MAX_DURATION_SECONDS:
            raise ValueError("Duration cannot exceed 99:59:59.")

        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state in (TimerState.RUNNING, TimerState.PAUSED):
            return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

        cleaned_task = task_name.strip()
        duration_ns = duration_seconds * NS_PER_SECOND
        self._config = SessionConfig(
            session_id=self._id_factory(),
            configured_duration_seconds=duration_seconds,
            configured_duration_ns=duration_ns,
            task_name=cleaned_task,
            started_at_utc=self._clock.now_utc(),
        )
        self._last_configured_seconds = duration_seconds
        self._last_task_name = cleaned_task
        self._elapsed_before_anchor_ns = 0
        self._anchor_ns = now_ns
        self._state = TimerState.RUNNING

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def pause(self) -> EngineResult:
        """Pause a running countdown, settling elapsed time first."""
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state is TimerState.RUNNING:
            self._elapsed_before_anchor_ns = self._current_elapsed_ns(now_ns)
            self._anchor_ns = None
            self._state = TimerState.PAUSED

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def resume(self) -> EngineResult:
        """Resume a paused countdown with a fresh monotonic anchor."""
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state is TimerState.PAUSED:
            self._anchor_ns = now_ns
            self._state = TimerState.RUNNING

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def finish_now(self) -> EngineResult:
        """Skip to the end of an active countdown, completing it immediately.

        Records actual active elapsed time (excluding pauses) rather than
        fabricating unworked duration, and emits the one-shot COMPLETED event.
        """
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state in (TimerState.RUNNING, TimerState.PAUSED) and self._config is not None:
            elapsed_ns = self._current_elapsed_ns(now_ns)
            self._elapsed_before_anchor_ns = elapsed_ns
            self._anchor_ns = None
            self._state = TimerState.COMPLETED
            terminal = self._emit_terminal_once(
                outcome=SessionOutcome.COMPLETED,
                active_elapsed_ns=elapsed_ns,
                remaining_ns=0,
            )

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def stop(self) -> EngineResult:
        """Stop an active countdown, finalizing partial active time once.

        If the deadline has already passed when stop is invoked, the session
        completes first and no stopped event is emitted.
        """
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state in (TimerState.RUNNING, TimerState.PAUSED) and self._config is not None:
            elapsed_ns = self._current_elapsed_ns(now_ns)
            self._elapsed_before_anchor_ns = elapsed_ns
            self._anchor_ns = None
            self._state = TimerState.STOPPED

            remaining_ns = max(0, self._config.configured_duration_ns - elapsed_ns)
            terminal = self._emit_terminal_once(
                outcome=SessionOutcome.STOPPED,
                active_elapsed_ns=elapsed_ns,
                remaining_ns=remaining_ns,
            )

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def reset(self) -> EngineResult:
        """Reset to IDLE restoring the last configured duration.

        Provisional baseline:
        - From RUNNING or PAUSED: cancels the attempt without a terminal event
          (unless the deadline had already passed before reset was invoked).
        - From COMPLETED or STOPPED: returns to IDLE while preserving already
          finalized history.
        """
        now_ns = self._clock.monotonic_ns()
        terminal = self._settle_running(now_ns)

        if self._state is not TimerState.IDLE:
            self._state = TimerState.IDLE
            self._config = None
            self._anchor_ns = None
            self._elapsed_before_anchor_ns = 0

        return EngineResult(snapshot=self._build_snapshot(now_ns), terminal_event=terminal)

    def _settle_running(self, now_ns: int) -> TerminalEvent | None:
        if self._state is not TimerState.RUNNING or self._config is None:
            return None

        elapsed_ns = self._current_elapsed_ns(now_ns)
        if elapsed_ns < self._config.configured_duration_ns:
            return None

        self._elapsed_before_anchor_ns = self._config.configured_duration_ns
        self._anchor_ns = None
        self._state = TimerState.COMPLETED
        return self._emit_terminal_once(
            outcome=SessionOutcome.COMPLETED,
            active_elapsed_ns=self._config.configured_duration_ns,
            remaining_ns=0,
        )

    def _emit_terminal_once(
        self,
        *,
        outcome: SessionOutcome,
        active_elapsed_ns: int,
        remaining_ns: int,
    ) -> TerminalEvent | None:
        if self._config is None:
            return None
        if self._config.session_id in self._finalized_session_ids:
            return None

        self._finalized_session_ids.add(self._config.session_id)
        return TerminalEvent(
            session_id=self._config.session_id,
            outcome=outcome,
            configured_duration_seconds=self._config.configured_duration_seconds,
            active_elapsed_ns=active_elapsed_ns,
            remaining_ns=remaining_ns,
            task_name=self._config.task_name,
            started_at_utc=self._config.started_at_utc,
            ended_at_utc=self._clock.now_utc(),
        )

    def _current_elapsed_ns(self, now_ns: int) -> int:
        if self._config is None:
            return 0
        if self._state is TimerState.RUNNING and self._anchor_ns is not None:
            delta_ns = max(0, now_ns - self._anchor_ns)
            return min(
                self._config.configured_duration_ns,
                self._elapsed_before_anchor_ns + delta_ns,
            )
        return min(self._config.configured_duration_ns, self._elapsed_before_anchor_ns)

    def _build_snapshot(self, now_ns: int) -> TimerSnapshot:
        if self._config is not None:
            elapsed_ns = self._current_elapsed_ns(now_ns)
            if self._state is TimerState.COMPLETED:
                remaining_ns = 0
            else:
                remaining_ns = max(0, self._config.configured_duration_ns - elapsed_ns)
            configured_seconds = self._config.configured_duration_seconds
            task_name = self._config.task_name
            session_id: str | None = self._config.session_id
        else:
            elapsed_ns = 0
            configured_seconds = self._last_configured_seconds
            remaining_ns = configured_seconds * NS_PER_SECOND
            task_name = self._last_task_name
            session_id = None

        displayed_seconds = ceil_remaining_seconds(remaining_ns)
        return TimerSnapshot(
            state=self._state,
            session_id=session_id,
            configured_seconds=configured_seconds,
            remaining_ns=remaining_ns,
            displayed_remaining_seconds=displayed_seconds,
            active_elapsed_ns=elapsed_ns,
            task_name=task_name,
            formatted_remaining=format_remaining(displayed_seconds),
            status_message=self._default_status_message(),
            is_error=False,
        )

    def _default_status_message(self) -> str:
        if self._state is TimerState.IDLE:
            if self._last_configured_seconds > 0:
                return "Ready."
            return "Ready."
        if self._state is TimerState.RUNNING:
            return "Running."
        if self._state is TimerState.PAUSED:
            return "Paused."
        if self._state is TimerState.COMPLETED:
            return "Completed."
        return "Stopped."
