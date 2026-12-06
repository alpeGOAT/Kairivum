"""Phase 5 unit tests: Windows sleep/hibernate auto-pause policy and missing-audio safety."""

from __future__ import annotations

from pathlib import Path

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import SessionOutcome, TerminalEvent, TimerState
from kairivum.infrastructure.audio import QtAudioPlayer
from kairivum.infrastructure.power import (
    PBT_APMSUSPEND,
    WM_POWERBROADCAST,
    AutoPauseOnSuspendPolicy,
    is_windows_suspend_message,
)


def test_windows_suspend_message_predicate() -> None:
    assert is_windows_suspend_message(WM_POWERBROADCAST, PBT_APMSUSPEND) is True
    # PBT_APMRESUMEAUTOMATIC (0x0012) must not trigger suspend pause
    assert is_windows_suspend_message(WM_POWERBROADCAST, 0x0012) is False
    # Other Windows messages must not trigger suspend pause
    assert is_windows_suspend_message(0x0010, PBT_APMSUSPEND) is False


def test_auto_pause_on_suspend_excludes_sleep_time(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    policy = AutoPauseOnSuspendPolicy(controller)

    # Idle -> no-op
    assert policy.on_system_suspend() is False
    assert controller.snapshot.state is TimerState.IDLE

    controller.start(300, task_name="Deep Work")
    fake_clock.advance_seconds(40)

    # System enters sleep -> auto-pauses at 260s remaining
    assert policy.on_system_suspend() is True
    assert controller.snapshot.state is TimerState.PAUSED
    assert controller.snapshot.formatted_remaining == "04:20"

    # Simulate 2 hours of system sleep while paused
    fake_clock.advance_seconds(7200)
    controller.tick()
    assert controller.snapshot.state is TimerState.PAUSED
    assert controller.snapshot.formatted_remaining == "04:20"

    # User resumes after wake -> still has 04:20 remaining
    controller.resume()
    assert controller.snapshot.state is TimerState.RUNNING
    assert controller.snapshot.formatted_remaining == "04:20"


def test_suspend_after_deadline_completes_instead_of_pausing(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    events: list[TerminalEvent] = []
    controller.subscribe_terminal_events(events.append)
    policy = AutoPauseOnSuspendPolicy(controller)

    controller.start(10)
    fake_clock.advance_seconds(15)

    # Deadline already passed before suspend arrived -> settles as COMPLETED
    assert policy.on_system_suspend() is False
    assert controller.snapshot.state is TimerState.COMPLETED
    assert len(events) == 1
    assert events[0].outcome is SessionOutcome.COMPLETED


def test_qt_audio_player_tolerates_missing_sound_file(qapp, tmp_path: Path) -> None:
    player = QtAudioPlayer(sound_path=tmp_path / "does-not-exist.wav")
    assert player.play_completion_chime() is False
