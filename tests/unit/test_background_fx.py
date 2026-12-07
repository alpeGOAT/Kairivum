"""Tests for the interactive monochrome dot-field background."""

from __future__ import annotations

import math

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.ui.background_fx import (
    DEFAULT_INTENSITY,
    RUNNING_DIM,
    DotField,
    InteractiveBackground,
)
from kairivum.ui.main_window import MainWindow


def _nearest(field: DotField, x: float, y: float):
    return min(field.dots, key=lambda d: (d.x - x) ** 2 + (d.y - y) ** 2)


def test_grid_covers_area_with_offset_rows() -> None:
    field = DotField()
    field.resize(440, 640)
    assert field.dots
    assert all(0 < d.x < 440 and 0 < d.y < 640 for d in field.dots)
    rows = sorted({d.y for d in field.dots})
    first_x = {y: min(d.x for d in field.dots if d.y == y) for y in rows[:2]}
    assert math.isclose(first_x[rows[1]] - first_x[rows[0]], field.spacing / 2.0)


def test_dot_scale_shrinks_in_small_window_and_stays_full_in_fullscreen() -> None:
    small = DotField()
    small.resize(480, 440)
    large = DotField()
    large.resize(1920, 1080)

    assert large.scale == 1.0
    assert small.scale < large.scale
    assert small.spacing < large.spacing
    assert small.radius < large.radius


def test_dots_rest_at_home_without_cursor() -> None:
    field = DotField(reduced_motion=True)
    field.resize(200, 200)
    changed = field.step(0.0, None)
    assert not changed
    assert field.presence == 0.0
    assert all(d.ox == 0.0 and d.oy == 0.0 for d in field.dots)
    assert all(d.influence == 0.0 and d.energy == 0.0 for d in field.dots)


def test_dots_near_cursor_brighten_and_far_ones_do_not() -> None:
    field = DotField(reduced_motion=True)
    field.resize(600, 600)
    assert field.step(0.0, (300.0, 300.0))

    near = _nearest(field, 330.0, 300.0)
    far = _nearest(field, 20.0, 20.0)
    assert near.influence > 0.9
    assert far.influence == 0.0


def test_presence_eases_in_and_out_with_cursor() -> None:
    field = DotField()
    field.resize(200, 200)
    field.step(0.0, (100.0, 100.0))
    assert 0.0 < field.presence < 0.2
    for i in range(200):
        field.step(i * 33.0, (100.0, 100.0))
    assert field.presence > 0.99
    field.step(0.0, None)
    assert field.presence < 0.99


def test_cursor_speed_scales_with_velocity_and_decays_when_still() -> None:
    slow = DotField()
    fast = DotField()
    slow.resize(600, 400)
    fast.resize(600, 400)

    for i in range(10):
        t = i * 33.0
        slow.step(t, (100.0 + i * 3.0, 200.0))
        fast.step(t, (100.0 + i * 45.0, 200.0))

    assert 0.0 < slow.speed < fast.speed
    assert fast.speed > 0.6
    assert max(d.energy for d in fast.dots) > max(d.energy for d in slow.dots)

    peak = fast.speed
    for i in range(10, 45):
        fast.step(i * 33.0, (505.0, 200.0))
    assert fast.speed < peak * 0.15


def test_fast_horizontal_sweep_nudges_dots_along_motion() -> None:
    field = DotField()
    field.resize(600, 400)
    for i in range(20):
        field.step(i * 33.0, (120.0, 200.0))
    for step_idx in range(1, 9):
        field.step((20 + step_idx) * 33.0, (120.0 + step_idx * 45.0, 200.0))

    probe = _nearest(field, field.cursor_x, field.cursor_y + 20.0)
    assert probe.ox > 0.5
    assert probe.energy > 0.2


def test_idle_field_stops_reporting_changes_after_settling() -> None:
    field = DotField()
    field.resize(240, 180)
    field.step(0.0, (120.0, 90.0))
    for i in range(1, 180):
        field.step(i * 33.0, None)
    assert not field.step(180 * 33.0, None)


def test_default_background_is_brighter_and_speed_boosts_luminance(qapp) -> None:
    assert DEFAULT_INTENSITY > 0.7
    still_bg = InteractiveBackground(reduced_motion=False)
    fast_bg = InteractiveBackground(reduced_motion=False)
    still_bg.resize(240, 180)
    fast_bg.resize(240, 180)
    still_bg.field.resize(240, 180)
    fast_bg.field.resize(240, 180)
    assert math.isclose(still_bg.target_level(), DEFAULT_INTENSITY)

    for i in range(12):
        t = i * 33.0
        still_bg.field.step(t, (120.0, 90.0))
        fast_bg.field.step(t, (20.0 + i * 16.0, 90.0))

    def _max_luma(widget: InteractiveBackground) -> int:
        img = widget.grab().toImage()
        return max(
            img.pixelColor(x, y).red()
            for x in range(img.width())
            for y in range(img.height())
        )

    still_peak = _max_luma(still_bg)
    fast_peak = _max_luma(fast_bg)
    assert still_peak > 120
    assert fast_peak > still_peak


def test_background_dims_while_running_and_hides_off_timer_tab(qapp) -> None:
    bg = InteractiveBackground(intensity=0.6, reduced_motion=True)
    assert math.isclose(bg.target_level(), 0.6)
    bg.set_running(True)
    assert math.isclose(bg.target_level(), 0.6 * RUNNING_DIM)
    bg.set_active(False)
    assert bg.target_level() == 0.0


def test_main_window_drives_background(qapp, fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)
    window = MainWindow(controller=controller)
    try:
        bg = window.background_fx
        assert window.centralWidget() is bg
        window.show()
        assert bg.is_animating

        window.duration_input.setText("10:00")
        window.primary_button.click()
        assert controller.snapshot.state is TimerState.RUNNING
        assert bg.target_level() < bg._intensity

        window.tabs.setCurrentIndex(window.tabs.count() - 1)
        if window.tabs.count() > 1:
            assert bg.target_level() == 0.0
        window.tabs.setCurrentIndex(0)
        assert bg.target_level() > 0.0

        window.hide()
        assert not bg.is_animating
    finally:
        window.allow_close()
        window.close()
