"""Application controller coordinating UI commands, snapshots, and terminal events."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from kairivum.domain.clock import Clock, SystemClock
from kairivum.domain.formatting import parse_duration_text
from kairivum.domain.models import EngineResult, TerminalEvent, TimerSnapshot, TimerState
from kairivum.domain.timer import TimerEngine

SnapshotListener = Callable[[TimerSnapshot], None]
TerminalEventListener = Callable[[TerminalEvent], None]


class ApplicationController:
    """Single shared controller observing one ``TimerEngine`` across all views."""

    def __init__(
        self,
        clock: Clock | None = None,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._clock: Clock = clock if clock is not None else SystemClock()
        self._engine = TimerEngine(clock=self._clock, id_factory=id_factory)
        self._snapshot_listeners: list[SnapshotListener] = []
        self._terminal_listeners: list[TerminalEventListener] = []
        self._snapshot: TimerSnapshot = self._engine.snapshot()

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def engine(self) -> TimerEngine:
        return self._engine

    @property
    def snapshot(self) -> TimerSnapshot:
        return self._snapshot

    def subscribe(self, listener: SnapshotListener) -> None:
        if listener not in self._snapshot_listeners:
            self._snapshot_listeners.append(listener)

    def unsubscribe(self, listener: SnapshotListener) -> None:
        if listener in self._snapshot_listeners:
            self._snapshot_listeners.remove(listener)

    def subscribe_terminal_events(self, listener: TerminalEventListener) -> None:
        if listener not in self._terminal_listeners:
            self._terminal_listeners.append(listener)

    def unsubscribe_terminal_events(self, listener: TerminalEventListener) -> None:
        if listener in self._terminal_listeners:
            self._terminal_listeners.remove(listener)

    def tick(self) -> TimerSnapshot:
        """Refresh engine state from the monotonic clock and publish visible changes."""
        result = self._engine.tick()
        self._handle_result(result, force_publish=False)
        return self._snapshot

    def start_from_text(self, duration_text: str, task_name: str = "") -> bool:
        """Validate duration input text and start a new countdown session."""
        try:
            seconds = parse_duration_text(duration_text)
        except ValueError as exc:
            self._publish_error(str(exc))
            return False

        return self.start(seconds, task_name=task_name)

    def start(self, duration_seconds: int, task_name: str = "") -> bool:
        """Start a countdown for a positive whole-second duration (optional task name)."""
        try:
            result = self._engine.start(duration_seconds, task_name=task_name)
        except ValueError as exc:
            self._publish_error(str(exc))
            return False

        started = result.snapshot.state is TimerState.RUNNING
        self._handle_result(result, force_publish=True)
        return started

    def pause(self) -> None:
        result = self._engine.pause()
        self._handle_result(result, force_publish=True)

    def resume(self) -> None:
        result = self._engine.resume()
        self._handle_result(result, force_publish=True)

    def reset(self) -> None:
        result = self._engine.reset()
        self._handle_result(result, force_publish=True)

    def stop(self) -> None:
        result = self._engine.stop()
        self._handle_result(result, force_publish=True)

    def finish_now(self) -> None:
        """Skip to the end of an active countdown and complete it immediately."""
        result = self._engine.finish_now()
        self._handle_result(result, force_publish=True)

    def report_storage_error(self, message: str) -> None:
        """Surface a local persistence error to views without mutating timer state."""
        self._publish_error(message)

    def _publish_error(self, message: str) -> None:
        base = self._engine.snapshot()
        error_snapshot = replace(base, status_message=message, is_error=True)
        self._publish_snapshot(error_snapshot)

    def _handle_result(self, result: EngineResult, *, force_publish: bool) -> None:
        previous = self._snapshot
        current = result.snapshot

        visible_changed = (
            previous.state is not current.state
            or previous.displayed_remaining_seconds != current.displayed_remaining_seconds
            or previous.session_id != current.session_id
            or previous.configured_seconds != current.configured_seconds
            or previous.task_name != current.task_name
            or previous.status_message != current.status_message
            or previous.is_error != current.is_error
        )

        if force_publish or visible_changed or result.terminal_event is not None:
            self._publish_snapshot(current)
        else:
            self._snapshot = current

        if result.terminal_event is not None:
            for listener in list(self._terminal_listeners):
                try:
                    listener(result.terminal_event)
                except Exception:
                    pass

    def _publish_snapshot(self, snapshot: TimerSnapshot) -> None:
        self._snapshot = snapshot
        for listener in list(self._snapshot_listeners):
            listener(snapshot)
