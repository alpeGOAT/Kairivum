"""Phase 1 & 2 UI tests for the main window bound to ApplicationController."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.ui.main_window import MainWindow


def test_main_window_start_stop_toggle_and_logo_click_reset(qapp, fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    window = MainWindow(controller=controller)

    try:
        assert window.windowTitle() == "Kairivum"
        assert window.brand_svg_widget is not None
        assert not window.windowIcon().isNull()
        assert window.countdown_label.text() == "00:00"
        assert window.primary_button.text() == "Start"
        assert window.finish_button.isHidden()

        # Invalid duration shows error without starting
        window.duration_input.setText("not-a-time")
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.IDLE
        assert controller.snapshot.is_error is True
        assert window.status_label.property("error") is True

        # Starting switches primary to Stop
        window.duration_input.setText("01:00:01")
        window.task_input.setText("")
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert window.countdown_label.text() == "01:00:01"
        assert window.primary_button.text() == "Stop"
        assert not window.duration_input.isEnabled()
        assert not window.task_input.isEnabled()

        # Tick down across the 1-hour boundary
        fake_clock.advance_seconds(2.0)
        controller.tick()
        assert window.countdown_label.text() == "59:59"

        # Clicking Stop pauses without resetting; primary returns to Start
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.PAUSED
        assert window.countdown_label.text() == "59:59"
        assert window.primary_button.text() == "Start"

        # Clicking Start resumes from 59:59
        fake_clock.advance_seconds(30.0)
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert window.countdown_label.text() == "59:59"
        assert window.primary_button.text() == "Stop"

        # Clicking the header Kairivum logo resets the timer to IDLE
        click = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(20, 20),
            QPointF(20, 20),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        window.brand_svg_widget.mousePressEvent(click)
        assert controller.snapshot.state is TimerState.IDLE
        assert window.countdown_label.text() == "01:00:01"
        assert window.primary_button.text() == "Start"
        assert window.duration_input.isEnabled()
        assert window.task_input.isEnabled()

        # Start again and click fast-forward -> completes immediately
        window.primary_button.click()
        assert not window.finish_button.isHidden()
        window.finish_button.click()
        assert controller.snapshot.state is TimerState.COMPLETED
        assert window.countdown_label.text() == "00:00"
        assert window.primary_button.text() == "Start"
        assert window.finish_button.isHidden()
    finally:
        window.close()


def test_quit_lives_in_header_and_start_from_inputs(qapp, fake_clock) -> None:
    from kairivum.domain.models import TimerState

    quits: list[int] = []
    controller = ApplicationController(clock=fake_clock)
    window = MainWindow(
        controller=controller,
        on_toggle_widget=lambda: None,
        on_quit=lambda: quits.append(1),
    )
    try:
        assert window.quit_button is not None
        assert window.quit_button.objectName() == "headerIconButton"
        assert window.quit_button.parent() is window.widget_toggle_button.parent()
        assert not window.tabs.widget(0).isAncestorOf(window.quit_button)
        window.quit_button.click()
        assert quits == [1]

        window.duration_input.setText("05:00")
        window.task_input.setText("Okuma")
        assert window.start_from_inputs() is True
        assert controller.snapshot.state is TimerState.RUNNING
        assert controller.snapshot.task_name == "Okuma"
        assert window.start_from_inputs() is False  # already running
    finally:
        window.close()
