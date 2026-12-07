"""Tests for the redesigned floating widget pill."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.infrastructure.settings import SettingsService
from kairivum.ui.floating_widget import (
    GRIP,
    RGB_ALPHA_IDLE,
    RGB_ALPHA_RUNNING,
    TEXT,
    FloatingWidget,
    rgb_wave_colors,
    rgb_wave_offset,
)


def _widget(controller, tmp_path, sounds=None):
    settings = SettingsService(QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    on_sound = (lambda **kw: sounds.append(kw["is_start"])) if sounds is not None else None
    return FloatingWidget(controller, settings, lambda: None, on_button_sound=on_sound)


def test_pill_layout_and_idle_state(qapp, fake_clock, tmp_path) -> None:
    widget = _widget(ApplicationController(clock=fake_clock), tmp_path)
    try:
        assert widget.size().width() == 360 and widget.size().height() == 96
        assert widget.countdown_label.text() == "00:00"
        assert widget.task_line.text() == "Idle"
        assert not widget.toggle_button.isHidden()
        assert widget.toggle_button.accessibleName() == "Start countdown"
        for button in (widget.main_button, widget.hide_button):
            assert button.accessibleName()
            assert button.width() == 44 and button.height() == 44
    finally:
        widget.close()


def test_task_name_dot_and_pause_resume(qapp, fake_clock, tmp_path) -> None:
    controller = ApplicationController(clock=fake_clock)
    sounds: list[bool] = []
    widget = _widget(controller, tmp_path, sounds)
    try:
        controller.start_from_text("38:12", task_name="Tez raporu")
        assert widget.task_line.text() == "Tez raporu"
        assert widget.task_line._dot.name().upper() == TEXT.upper()
        assert not widget.toggle_button.isHidden()
        assert widget.toggle_button.accessibleName() == "Pause countdown"

        widget.toggle_button.click()
        assert controller.snapshot.state is TimerState.PAUSED
        assert widget.task_line._dot.name().upper() == GRIP.upper()
        assert widget.toggle_button.accessibleName() == "Resume countdown"

        widget.toggle_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert sounds == [False, True]
    finally:
        widget.close()


def test_long_durations_shrink_to_fit(qapp, fake_clock, tmp_path) -> None:
    controller = ApplicationController(clock=fake_clock)
    widget = _widget(controller, tmp_path)
    try:
        controller.start_from_text("99:59:59")
        widget.show()
        qapp.processEvents()
        assert widget.countdown_label.text() == "99:59:59"
        assert widget.countdown_label.sizeHint().width() <= widget.countdown_label.width()
    finally:
        widget.close()


def test_rgb_wave_tiles_and_flows(qapp) -> None:
    stops = rgb_wave_colors(1.0)
    assert stops[0][0] == 0.0 and stops[-1][0] == 1.0
    assert stops[0][1].rgb() == stops[-1][1].rgb()  # seamless repeat
    assert len({c.hue() for _, c in stops[:-1]}) == len(stops) - 1
    assert rgb_wave_offset(0.0, 360) == 0.0
    assert 0.0 < rgb_wave_offset(1.0, 360) < 360
    assert rgb_wave_offset(4.0, 360) == 0.0  # one full cycle per period


def test_rgb_border_brightens_while_running_and_stops_when_hidden(
    qapp, fake_clock, tmp_path
) -> None:
    controller = ApplicationController(clock=fake_clock)
    widget = _widget(controller, tmp_path)
    try:
        widget._reduced_motion = False
        widget.show()
        assert widget.is_wave_animating
        assert not widget._running
        controller.start_from_text("10:00")
        assert widget._running
        assert RGB_ALPHA_RUNNING > RGB_ALPHA_IDLE
        widget.hide()
        assert not widget.is_wave_animating
    finally:
        widget.close()


def test_play_button_starts_from_last_saved_duration_when_idle(
    qapp, fake_clock, tmp_path
) -> None:
    controller = ApplicationController(clock=fake_clock)
    sounds: list[bool] = []
    widget = _widget(controller, tmp_path, sounds)
    try:
        widget._settings.save_last_duration("12:00")
        widget.toggle_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert controller.snapshot.configured_seconds == 12 * 60
        assert widget.toggle_button.accessibleName() == "Pause countdown"
        assert sounds == [True]
    finally:
        widget.close()


def test_play_button_delegates_start_to_owner(qapp, fake_clock, tmp_path) -> None:
    controller = ApplicationController(clock=fake_clock)
    settings = SettingsService(QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    calls: list[int] = []
    widget = FloatingWidget(
        controller, settings, lambda: None, on_start=lambda: calls.append(1)
    )
    try:
        widget.toggle_button.click()
        assert calls == [1]
        assert controller.snapshot.state is TimerState.IDLE
    finally:
        widget.close()
