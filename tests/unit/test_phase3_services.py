"""Phase 3 unit tests: geometry clamping, isolated QSettings, notifications, and chime."""

from __future__ import annotations

import wave

from PySide6.QtCore import QPoint, QSettings

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.infrastructure.notifications import NotificationService
from kairivum.infrastructure.resources import find_optional_asset
from kairivum.infrastructure.settings import (
    RectTuple,
    SettingsService,
    clamp_position_to_screens,
    snap_position_to_screen_edges,
)


class FakeNotifier:
    def __init__(self, *, should_fail: bool = False) -> None:
        self.calls: list[tuple[str, str]] = []
        self.should_fail = should_fail

    def notify_completion(self, title: str, message: str) -> bool:
        if self.should_fail:
            raise RuntimeError("Notification suppressed or failed")
        self.calls.append((title, message))
        return True


class FakeAudioPlayer:
    def __init__(self, *, should_fail: bool = False) -> None:
        self.play_count = 0
        self.should_fail = should_fail

    def play_completion_chime(self) -> bool:
        if self.should_fail:
            raise RuntimeError("Audio device unavailable")
        self.play_count += 1
        return True


def test_clamp_position_keeps_visible_and_relocates_after_monitor_removal() -> None:
    primary = RectTuple(0, 0, 1920, 1080)
    secondary = RectTuple(1920, 0, 1920, 1080)

    # Valid position on primary stays unchanged
    assert clamp_position_to_screens(400, 300, 220, 108, [primary]) == (400, 300)

    # Valid position on secondary monitor stays on secondary when connected
    assert clamp_position_to_screens(2400, 200, 220, 108, [primary, secondary]) == (2400, 200)

    # After secondary monitor is removed, widget relocates inside primary screen
    rx, ry = clamp_position_to_screens(2400, 200, 220, 108, [primary])
    assert 0 <= rx <= 1920 - 220
    assert 0 <= ry <= 1080 - 108

    # Negative off-screen coordinates clamp to top-left
    assert clamp_position_to_screens(-500, -300, 220, 108, [primary]) == (0, 0)


def test_snap_position_to_screen_edges_snaps_near_edges_and_preserves_middle() -> None:
    primary = RectTuple(0, 0, 1920, 1080)
    # Near top-left corner snaps cleanly to (16, 16)
    assert snap_position_to_screen_edges(8, 22, 360, 96, [primary]) == (16, 16)
    # Near bottom-right corner snaps cleanly to (1920-360-16, 1080-96-16)
    assert snap_position_to_screen_edges(1550, 970, 360, 96, [primary]) == (1544, 968)
    # Far from edges stays untouched
    assert snap_position_to_screen_edges(600, 400, 360, 96, [primary]) == (600, 400)


def test_settings_service_persists_widget_position_in_isolated_file(tmp_path) -> None:
    ini_path = str(tmp_path / "kairivum-test.ini")
    s1 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    assert s1.load_widget_position() is None

    s1.save_widget_position(QPoint(640, 420))

    s2 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    assert s2.load_widget_position() == QPoint(640, 420)


def test_settings_service_persists_last_valid_duration_and_ignores_invalid(tmp_path) -> None:
    ini_path = str(tmp_path / "duration-test.ini")
    raw_qsettings = QSettings(ini_path, QSettings.Format.IniFormat)
    s1 = SettingsService(raw_qsettings)
    assert s1.load_last_duration() == "25:00"

    s1.save_last_duration("  45:00  ")
    s1.save_last_duration("not-a-duration")
    s1.save_last_duration("")

    s2 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    assert s2.load_last_duration() == "45:00"

    # Corrupted stored value falls back cleanly to default
    raw_qsettings.setValue(SettingsService.KEY_LAST_DURATION, "999:99:99")
    raw_qsettings.sync()
    s3 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    assert s3.load_last_duration() == "25:00"


def test_notifications_fire_once_on_completion_and_never_on_stop_or_reset(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    notifier = FakeNotifier()
    audio = FakeAudioPlayer()
    service = NotificationService(notifier=notifier, audio_player=audio)
    controller.subscribe_terminal_events(service.handle_terminal_event)

    # Reset while running -> no alert
    controller.start(30, task_name="Draft")
    fake_clock.advance_seconds(10)
    controller.reset()
    assert notifier.calls == []
    assert audio.play_count == 0

    # Stop while running -> no alert
    controller.start(30, task_name="Draft")
    fake_clock.advance_seconds(10)
    controller.stop()
    assert notifier.calls == []
    assert audio.play_count == 0

    # Natural completion -> exactly one notification and one chime
    controller.start(10, task_name="Focus")
    fake_clock.advance_seconds(10)
    controller.tick()
    controller.tick()
    controller.tick()

    assert len(notifier.calls) == 1
    assert "Focus" in notifier.calls[0][1]
    assert audio.play_count == 1


def test_notification_and_audio_failures_do_not_corrupt_timer_state(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    notifier = FakeNotifier(should_fail=True)
    audio = FakeAudioPlayer(should_fail=True)
    service = NotificationService(notifier=notifier, audio_player=audio)
    controller.subscribe_terminal_events(service.handle_terminal_event)

    controller.start(5)
    fake_clock.advance_seconds(5)
    controller.tick()

    assert controller.snapshot.state is TimerState.COMPLETED
    assert controller.snapshot.formatted_remaining == "00:00"


def test_synthesized_chime_and_tick_tock_wavs_are_valid_pcm() -> None:
    for filename in ("chime.wav", "tick.wav", "tock.wav"):
        sound_path = find_optional_asset("sounds", filename)
        assert sound_path is not None
        with wave.open(str(sound_path), "rb") as wav:
            assert wav.getnchannels() == 1
            assert wav.getsampwidth() == 2
            assert wav.getframerate() == 44100
            assert wav.getnframes() > 0
