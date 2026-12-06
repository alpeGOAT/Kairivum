"""Phase 1 & 2 UI tests for the main window bound to ApplicationController."""

from __future__ import annotations

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.ui.main_window import MainWindow


def test_main_window_controls_inputs_and_live_ticks(qapp, fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    window = MainWindow(controller=controller)

    try:
        assert window.windowTitle() == "Kairivum"
        assert window.brand_svg_widget is not None
        assert not window.windowIcon().isNull()
        assert window.countdown_label.text() == "00:00"

        # Five controls exist
        for button in (
            window.start_button,
            window.pause_button,
            window.resume_button,
            window.reset_button,
            window.stop_button,
        ):
            assert button.text()

        # Invalid duration shows error without starting
        window.duration_input.setText("not-a-time")
        window.start_button.click()
        assert controller.snapshot.state is TimerState.IDLE
        assert controller.snapshot.is_error is True
        assert window.status_label.property("error") is True

        # Empty task name is allowed; inputs lock while active
        window.duration_input.setText("01:00:01")
        window.task_input.setText("")
        window.start_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert window.countdown_label.text() == "01:00:01"
        assert not window.duration_input.isEnabled()
        assert not window.task_input.isEnabled()
        assert window.pause_button.isEnabled()
        assert not window.start_button.isEnabled()

        # Tick down across the 1-hour boundary
        fake_clock.advance_seconds(2.0)
        controller.tick()
        assert window.countdown_label.text() == "59:59"

        # Pause -> Resume -> Stop flow via UI controls
        window.pause_button.click()
        assert controller.snapshot.state is TimerState.PAUSED
        assert window.resume_button.isEnabled()
        assert not window.duration_input.isEnabled()

        window.resume_button.click()
        assert controller.snapshot.state is TimerState.RUNNING

        fake_clock.advance_seconds(10.0)
        window.stop_button.click()
        assert controller.snapshot.state is TimerState.STOPPED
        assert window.countdown_label.text() == "59:49"
        assert window.duration_input.isEnabled()
        assert window.task_input.isEnabled()
        assert window.start_button.isEnabled()

        # Reset returns to IDLE with configured duration
        window.reset_button.click()
        assert controller.snapshot.state is TimerState.IDLE
        assert window.countdown_label.text() == "01:00:01"
    finally:
        window.close()
