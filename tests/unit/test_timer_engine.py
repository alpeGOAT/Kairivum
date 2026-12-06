"""Phase 2 deterministic tests for TimerEngine and ApplicationController."""

from __future__ import annotations

from datetime import timedelta

import pytest

from kairivum.application.controller import ApplicationController
from kairivum.domain.formatting import NS_PER_SECOND
from kairivum.domain.models import SessionOutcome, TerminalEvent, TimerState
from kairivum.domain.timer import TimerEngine


def _make_id_generator():
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"session-{counter}"

    return next_id


def test_delayed_callback_60s_at_12_4s_displays_00_48(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())
    engine.start(60, task_name="Focus")

    fake_clock.advance_seconds(12.4)
    result = engine.tick()

    assert result.terminal_event is None
    assert result.snapshot.state is TimerState.RUNNING
    assert result.snapshot.remaining_ns == 47_600_000_000
    assert result.snapshot.displayed_remaining_seconds == 48
    assert result.snapshot.formatted_remaining == "00:48"


def test_pause_excludes_paused_interval_and_keeps_session_id(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())
    started = engine.start(100, task_name="Writing")
    session_id = started.snapshot.session_id

    fake_clock.advance_seconds(25.0)
    paused = engine.pause()
    assert paused.snapshot.state is TimerState.PAUSED
    assert paused.snapshot.active_elapsed_ns == 25 * NS_PER_SECOND
    assert paused.snapshot.remaining_ns == 75 * NS_PER_SECOND
    assert paused.snapshot.session_id == session_id

    # Long pause must not consume active time
    fake_clock.advance_seconds(3600.0)
    tick_while_paused = engine.tick()
    assert tick_while_paused.snapshot.state is TimerState.PAUSED
    assert tick_while_paused.snapshot.remaining_ns == 75 * NS_PER_SECOND

    resumed = engine.resume()
    assert resumed.snapshot.state is TimerState.RUNNING
    assert resumed.snapshot.session_id == session_id
    assert resumed.snapshot.remaining_ns == 75 * NS_PER_SECOND

    fake_clock.advance_seconds(75.0)
    done = engine.tick()
    assert done.snapshot.state is TimerState.COMPLETED
    assert done.snapshot.formatted_remaining == "00:00"
    assert done.terminal_event is not None
    assert done.terminal_event.session_id == session_id
    assert done.terminal_event.outcome is SessionOutcome.COMPLETED
    assert done.terminal_event.active_elapsed_ns == 100 * NS_PER_SECOND


def test_wall_clock_jump_does_not_affect_countdown(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())
    engine.start(300)

    fake_clock.shift_wall_clock(timedelta(hours=5))
    after_forward_jump = engine.tick()
    assert after_forward_jump.snapshot.remaining_ns == 300 * NS_PER_SECOND
    assert after_forward_jump.snapshot.formatted_remaining == "05:00"

    fake_clock.shift_wall_clock(timedelta(hours=-8))
    after_backward_jump = engine.tick()
    assert after_backward_jump.snapshot.remaining_ns == 300 * NS_PER_SECOND
    assert after_backward_jump.snapshot.formatted_remaining == "05:00"


def test_hour_to_minute_format_transition_and_zero_only_at_completion(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())
    started = engine.start(3602)
    assert started.snapshot.formatted_remaining == "01:00:02"

    # 3599.5s remaining -> rounds up to 3600 -> 01:00:00 (never 60:00)
    fake_clock.advance_seconds(2.5)
    assert engine.tick().snapshot.formatted_remaining == "01:00:00"

    # Drop below 3600 displayed seconds -> switches to MM:SS
    fake_clock.advance_seconds(0.5)
    assert engine.tick().snapshot.formatted_remaining == "59:59"

    # 1 nanosecond remaining -> still 00:01, not 00:00
    fake_clock.advance_ns(3599 * NS_PER_SECOND - 1)
    almost_done = engine.tick()
    assert almost_done.snapshot.state is TimerState.RUNNING
    assert almost_done.snapshot.formatted_remaining == "00:01"
    assert almost_done.terminal_event is None

    # Exact deadline -> 00:00 and COMPLETED
    fake_clock.advance_ns(1)
    done = engine.tick()
    assert done.snapshot.state is TimerState.COMPLETED
    assert done.snapshot.formatted_remaining == "00:00"
    assert done.terminal_event is not None
    assert done.terminal_event.outcome is SessionOutcome.COMPLETED


@pytest.mark.parametrize("competing_command", ["pause", "stop", "reset"])
def test_deadline_settles_before_competing_command(fake_clock, competing_command: str) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())
    engine.start(10, task_name="Sprint")

    # Deadline passes before UI tick fires
    fake_clock.advance_seconds(15.0)
    result = getattr(engine, competing_command)()

    assert result.terminal_event is not None
    assert result.terminal_event.outcome is SessionOutcome.COMPLETED
    assert result.terminal_event.active_elapsed_ns == 10 * NS_PER_SECOND

    if competing_command == "reset":
        assert result.snapshot.state is TimerState.IDLE
        assert result.snapshot.formatted_remaining == "00:10"
    else:
        assert result.snapshot.state is TimerState.COMPLETED
        assert result.snapshot.formatted_remaining == "00:00"

    # Repeated ticks/commands must never emit a second terminal event
    assert engine.tick().terminal_event is None
    assert engine.stop().terminal_event is None
    assert engine.pause().terminal_event is None


def test_stop_and_reset_provisional_semantics_and_new_session_ids(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())

    # 1. Reset while RUNNING cancels attempt with no terminal event
    r1 = engine.start(120, task_name="Draft")
    assert r1.snapshot.session_id == "session-1"
    fake_clock.advance_seconds(30)
    reset_running = engine.reset()
    assert reset_running.snapshot.state is TimerState.IDLE
    assert reset_running.snapshot.formatted_remaining == "02:00"
    assert reset_running.terminal_event is None

    # 2. Stop while RUNNING finalizes partial active time once and retains remaining display
    r2 = engine.start(120, task_name="Draft")
    assert r2.snapshot.session_id == "session-2"
    fake_clock.advance_seconds(45)
    stopped = engine.stop()
    assert stopped.snapshot.state is TimerState.STOPPED
    assert stopped.snapshot.formatted_remaining == "01:15"
    assert stopped.terminal_event is not None
    assert stopped.terminal_event.session_id == "session-2"
    assert stopped.terminal_event.outcome is SessionOutcome.STOPPED
    assert stopped.terminal_event.active_elapsed_ns == 45 * NS_PER_SECOND

    # Repeated stop is a no-op
    assert engine.stop().terminal_event is None

    # 3. Reset from STOPPED returns to IDLE without creating another terminal event
    reset_stopped = engine.reset()
    assert reset_stopped.snapshot.state is TimerState.IDLE
    assert reset_stopped.snapshot.formatted_remaining == "02:00"
    assert reset_stopped.terminal_event is None

    # 4. Restart creates a new session ID
    r3 = engine.start(120, task_name="Draft")
    assert r3.snapshot.session_id == "session-3"
    assert r3.snapshot.state is TimerState.RUNNING


def test_invalid_and_repeated_commands_do_not_corrupt_state(fake_clock) -> None:
    engine = TimerEngine(clock=fake_clock, id_factory=_make_id_generator())

    # Commands from IDLE are safe no-ops
    assert engine.pause().snapshot.state is TimerState.IDLE
    assert engine.resume().snapshot.state is TimerState.IDLE
    assert engine.stop().snapshot.state is TimerState.IDLE
    assert engine.reset().snapshot.state is TimerState.IDLE

    # Start while RUNNING is ignored and keeps original immutable config
    first = engine.start(60, task_name="First")
    fake_clock.advance_seconds(5)
    ignored = engine.start(999, task_name="Other")
    assert ignored.snapshot.session_id == first.snapshot.session_id
    assert ignored.snapshot.configured_seconds == 60
    assert ignored.snapshot.task_name == "First"
    assert ignored.snapshot.displayed_remaining_seconds == 55


def test_controller_publishes_terminal_event_once_across_repeated_ticks(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock, id_factory=_make_id_generator())
    events: list[TerminalEvent] = []
    controller.subscribe_terminal_events(events.append)

    assert controller.start(5, task_name="Café ☕") is True
    fake_clock.advance_seconds(10)

    controller.tick()
    controller.tick()
    controller.pause()
    controller.stop()

    assert len(events) == 1
    assert events[0].outcome is SessionOutcome.COMPLETED
    assert events[0].task_name == "Café ☕"
    assert controller.snapshot.state is TimerState.COMPLETED
    assert controller.snapshot.formatted_remaining == "00:00"


def test_max_duration_boundary_99_59_59_enforced(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock, id_factory=_make_id_generator())

    assert controller.start(360_000) is False
    assert controller.snapshot.state is TimerState.IDLE
    assert controller.snapshot.is_error is True
    assert "99:59:59" in controller.snapshot.status_message

    assert controller.start(359_999) is True
    assert controller.snapshot.state is TimerState.RUNNING
    assert controller.snapshot.formatted_remaining == "99:59:59"


def test_finish_now_completes_immediately_with_actual_elapsed_time(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock, id_factory=_make_id_generator())
    events: list[TerminalEvent] = []
    controller.subscribe_terminal_events(events.append)

    # No-op when IDLE
    controller.finish_now()
    assert controller.snapshot.state is TimerState.IDLE
    assert events == []

    controller.start(300, task_name="Sprint")
    fake_clock.advance_seconds(90)
    controller.pause()
    fake_clock.advance_seconds(600)  # paused time must not be counted
    controller.finish_now()

    assert controller.snapshot.state is TimerState.COMPLETED
    assert controller.snapshot.formatted_remaining == "00:00"
    assert len(events) == 1
    assert events[0].outcome is SessionOutcome.COMPLETED
    assert events[0].active_elapsed_ns == 90 * NS_PER_SECOND
    assert events[0].remaining_ns == 0

    # Repeated finish_now must not duplicate terminal event
    controller.finish_now()
    assert len(events) == 1
