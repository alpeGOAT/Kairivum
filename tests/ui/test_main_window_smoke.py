"""Phase 1 & 2 UI tests for the main window bound to ApplicationController."""

from __future__ import annotations

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.ui.main_window import MainWindow


def test_main_window_start_stop_toggle_and_reset_on_pause(qapp, fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    window = MainWindow(controller=controller)

    try:
        assert window.windowTitle() == "Kairivum"
        assert window.brand_svg_widget is not None
        assert not window.windowIcon().isNull()
        assert window.countdown_label.text() == "00:00"

        # Idle shows only Start; Reset is hidden
        assert window.primary_button.text() == "Start"
        assert window.reset_button.isHidden()

        # Invalid duration shows error without starting
        window.duration_input.setText("not-a-time")
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.IDLE
        assert controller.snapshot.is_error is True
        assert window.status_label.property("error") is True

        # Starting switches primary to Stop; Reset stays hidden while running
        window.duration_input.setText("01:00:01")
        window.task_input.setText("")
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert window.countdown_label.text() == "01:00:01"
        assert window.primary_button.text() == "Stop"
        assert window.reset_button.isHidden()
        assert not window.duration_input.isEnabled()
        assert not window.task_input.isEnabled()

        # Tick down across the 1-hour boundary
        fake_clock.advance_seconds(2.0)
        controller.tick()
        assert window.countdown_label.text() == "59:59"

        # Clicking Stop pauses without resetting; primary returns to Start and Reset appears
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.PAUSED
        assert window.countdown_label.text() == "59:59"
        assert window.primary_button.text() == "Start"
        assert not window.reset_button.isHidden()

        # Clicking Start resumes from 59:59 and hides Reset again
        fake_clock.advance_seconds(30.0)
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert window.countdown_label.text() == "59:59"
        assert window.primary_button.text() == "Stop"
        assert window.reset_button.isHidden()

        # Stop then Reset -> returns to IDLE with configured duration and hides Reset
        window.primary_button.click()
        assert not window.reset_button.isHidden()
        window.reset_button.click()
        assert controller.snapshot.state is TimerState.IDLE
        assert window.countdown_label.text() == "01:00:01"
        assert window.primary_button.text() == "Start"
        assert window.reset_button.isHidden()
        assert window.duration_input.isEnabled()
        assert window.task_input.isEnabled()
    finally:
        window.close()
