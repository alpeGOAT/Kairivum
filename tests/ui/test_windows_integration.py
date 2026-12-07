"""Phase 3 UI integration tests: shared controller, floating widget, and tray lifecycle."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent

from kairivum.app import create_runtime
from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.infrastructure.settings import SettingsService
from kairivum.infrastructure.single_instance import SingleInstanceGuard
from kairivum.ui.main_window import MainWindow
from kairivum.ui.tray import build_tray_icon


class SilentAudio:
    def __init__(self) -> None:
        self.play_count = 0
        self.click_count = 0

    def play_completion_chime(self) -> bool:
        self.play_count += 1
        return True

    def play_button_click(self, *, is_start: bool = True) -> bool:
        self.click_count += 1
        return True


class RecordingNotifier:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def notify_completion(self, title: str, message: str) -> bool:
        self.messages.append((title, message))
        return True


def test_tray_icons_load_for_both_dark_and_light_taskbars(qapp) -> None:
    dark_icon = build_tray_icon(use_light_taskbar=False)
    light_icon = build_tray_icon(use_light_taskbar=True)
    assert not dark_icon.isNull()
    assert not light_icon.isNull()


def test_main_window_and_floating_widget_share_countdown_and_drag_persists(
    qapp, fake_clock, tmp_path
) -> None:
    ini_path = str(tmp_path / "ui-test.ini")
    settings = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    repo = SessionRepository(tmp_path / "ui-test.db")
    audio = SilentAudio()
    notifier = RecordingNotifier()

    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=audio,
        notifier=notifier,
        tray_available_override=False,
    )

    try:
        # When tray is unavailable, closing main window exits normally (no trap)
        assert runtime.app.quitOnLastWindowClosed() is True

        # Start countdown from main window
        runtime.main_window.duration_input.setText("01:00")
        runtime.main_window.task_input.setText("Review")
        runtime.main_window.primary_button.click()

        # Show floating widget — both views display identical remaining time
        runtime.toggle_floating_widget()
        assert runtime.floating_widget.isVisible()
        assert runtime.main_window.countdown_label.text() == "01:00"
        assert runtime.floating_widget.countdown_label.text() == "01:00"

        # Advance fake clock and tick -> both views stay synchronized
        fake_clock.advance_seconds(12.4)
        runtime.controller.tick()
        assert runtime.main_window.countdown_label.text() == "00:48"
        assert runtime.floating_widget.countdown_label.text() == "00:48"

        # Simulate dragging the floating widget by (+40, +30) without clicking buttons
        start_pos = runtime.floating_widget.pos()
        press_local = QPointF(10, 10)
        press_global = QPointF(start_pos + QPoint(10, 10))
        move_global = QPointF(start_pos + QPoint(50, 40))

        press_ev = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            press_local,
            press_global,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        move_ev = QMouseEvent(
            QEvent.Type.MouseMove,
            press_local,
            move_global,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        release_ev = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            press_local,
            move_global,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )

        runtime.floating_widget.mousePressEvent(press_ev)
        runtime.floating_widget.mouseMoveEvent(move_ev)
        runtime.floating_widget.mouseReleaseEvent(release_ev)

        saved_pos = settings.load_widget_position()
        assert saved_pos is not None
        assert saved_pos == runtime.floating_widget.pos()

        # Hide floating widget -> countdown continues uninterrupted
        runtime.floating_widget.hide_button.click()
        assert not runtime.floating_widget.isVisible()
        assert runtime.controller.snapshot.state is TimerState.RUNNING

        # Reach completion -> single notification + single chime
        fake_clock.advance_seconds(50.0)
        runtime.controller.tick()
        assert runtime.controller.snapshot.state is TimerState.COMPLETED
        assert runtime.main_window.countdown_label.text() == "00:00"
        assert runtime.floating_widget.countdown_label.text() == "00:00"
        assert len(notifier.messages) == 1
        assert audio.play_count == 1
    finally:
        runtime.refresh_timer.stop()
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        repo.close()


def test_close_to_tray_hides_main_window_without_stopping_timer(
    qapp, fake_clock, tmp_path
) -> None:
    ini_path = str(tmp_path / "tray-test.ini")
    settings = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    repo = SessionRepository(tmp_path / "tray-test.db")
    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=SilentAudio(),
        notifier=RecordingNotifier(),
        tray_available_override=True,
    )

    try:
        assert runtime.app.quitOnLastWindowClosed() is False
        runtime.main_window.show()
        runtime.controller.start(60)

        # Closing main window hides to tray rather than stopping the timer
        runtime.main_window.close()
        assert not runtime.main_window.isVisible()
        assert runtime.controller.snapshot.state is TimerState.RUNNING

        # Tray action restores main window
        assert runtime.tray.show_main_action is not None
        runtime.tray.show_main_action.trigger()
        assert runtime.main_window.isVisible()

        # Tray Pause/Resume controls operate on the same controller
        assert runtime.tray.pause_action is not None
        runtime.tray.pause_action.trigger()
        assert runtime.controller.snapshot.state is TimerState.PAUSED
    finally:
        runtime.refresh_timer.stop()
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        repo.close()


def test_main_window_remembers_last_started_duration_across_restarts(
    qapp, fake_clock, tmp_path
) -> None:
    ini_path = str(tmp_path / "last-duration.ini")
    settings1 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    w1 = MainWindow(controller=ApplicationController(clock=fake_clock), settings=settings1)
    try:
        assert w1.duration_input.text() == "25:00"
        w1.duration_input.setText("50:00")
        w1.primary_button.click()
    finally:
        w1.allow_close()
        w1.close()

    settings2 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    w2 = MainWindow(controller=ApplicationController(clock=fake_clock), settings=settings2)
    try:
        assert w2.duration_input.text() == "50:00"
        # Invalid attempt does not overwrite remembered duration
        w2.duration_input.setText("invalid")
        w2.primary_button.click()
    finally:
        w2.allow_close()
        w2.close()

    settings3 = SettingsService(QSettings(ini_path, QSettings.Format.IniFormat))
    assert settings3.load_last_duration() == "50:00"


def test_single_instance_guard_wakes_hidden_tray_window_and_blocks_duplicate(
    qapp, fake_clock, tmp_path
) -> None:
    import uuid

    pipe_name = f"KairivumTest-{uuid.uuid4().hex[:12]}"
    primary_guard = SingleInstanceGuard(server_name=pipe_name)
    assert primary_guard.try_acquire() is True

    settings = SettingsService(QSettings(str(tmp_path / "si.ini"), QSettings.Format.IniFormat))
    repo = SessionRepository(tmp_path / "si.db")
    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=SilentAudio(),
        notifier=RecordingNotifier(),
        tray_available_override=True,
        single_instance=primary_guard,
    )

    try:
        runtime.main_window.show()
        runtime.main_window.close()  # hides to tray
        assert not runtime.main_window.isVisible()

        second_guard = SingleInstanceGuard(server_name=pipe_name)
        assert second_guard.try_acquire() is False
        qapp.processEvents()
        assert runtime.main_window.isVisible()
    finally:
        runtime.refresh_timer.stop()
        runtime.app.removeNativeEventFilter(runtime.power_filter)
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        primary_guard.close()
        repo.close()

    reopened_guard = SingleInstanceGuard(server_name=pipe_name)
    try:
        assert reopened_guard.try_acquire() is True
    finally:
        reopened_guard.close()
