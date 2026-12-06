"""Phase 5 usability tests: keyboard access, accessible names, DPI fit, and multi-monitor."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent

from kairivum.app import create_runtime
from kairivum.domain.models import TimerState
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.infrastructure.settings import (
    RectTuple,
    SettingsService,
    clamp_position_to_screens,
)


class _SilentAudio:
    def play_completion_chime(self) -> bool:
        return True

    def play_button_click(self, *, is_start: bool = True) -> bool:
        return True


class _SilentNotifier:
    def notify_completion(self, title: str, message: str) -> bool:
        return True


def test_keyboard_enter_starts_and_escape_hides_floating_widget(
    qapp, fake_clock, tmp_path
) -> None:
    repo = SessionRepository(tmp_path / "ux.db")
    settings = SettingsService(QSettings(str(tmp_path / "ux.ini"), QSettings.Format.IniFormat))
    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=_SilentAudio(),
        notifier=_SilentNotifier(),
        tray_available_override=False,
    )

    try:
        # All key controls have non-empty accessible names
        for widget in (
            runtime.main_window.countdown_label,
            runtime.main_window.duration_input,
            runtime.main_window.task_input,
            runtime.main_window.primary_button,
            runtime.floating_widget,
            runtime.floating_widget.main_button,
            runtime.floating_widget.hide_button,
        ):
            assert widget.accessibleName()

        # Pressing Enter in duration_input previews duration WITHOUT starting the timer
        runtime.main_window.duration_input.setText("99:59:59")
        runtime.main_window.duration_input.returnPressed.emit()
        assert runtime.controller.snapshot.state is TimerState.IDLE
        assert runtime.main_window.countdown_label.text() == "99:59:59"

        # Clicking Start manually starts the countdown
        runtime.main_window.primary_button.click()
        assert runtime.controller.snapshot.state is TimerState.RUNNING
        assert runtime.main_window.countdown_label.text() == "99:59:59"

        # 99:59:59 fits inside both windows without clipping
        runtime.main_window.show()
        runtime.toggle_floating_widget()
        qapp.processEvents()
        assert runtime.main_window.countdown_label.sizeHint().width() <= runtime.main_window.width()
        assert (
            runtime.floating_widget.countdown_label.sizeHint().width()
            <= runtime.floating_widget.width()
        )

        # Pressing Escape on FloatingWidget hides it without stopping timer
        esc = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        runtime.floating_widget.keyPressEvent(esc)
        assert not runtime.floating_widget.isVisible()
        assert runtime.controller.snapshot.state is TimerState.RUNNING
    finally:
        runtime.refresh_timer.stop()
        runtime.app.removeNativeEventFilter(runtime.power_filter)
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        repo.close()


def test_negative_coordinate_left_monitor_clamping() -> None:
    primary = RectTuple(0, 0, 1920, 1080)
    left_monitor = RectTuple(-1920, 0, 1920, 1080)

    # Stays on left monitor while connected
    assert clamp_position_to_screens(-800, 200, 236, 116, [primary, left_monitor]) == (-800, 200)

    # Relocates cleanly onto primary monitor once left monitor is removed
    rx, ry = clamp_position_to_screens(-800, 200, 236, 116, [primary])
    assert 0 <= rx <= 1920 - 236
    assert 0 <= ry <= 1080 - 116
