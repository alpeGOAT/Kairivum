"""Tests for the interactive feather-field background."""

from __future__ import annotations

import math

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState
from kairivum.ui.background_fx import (
    BASE_ANGLE,
    RUNNING_DIM,
    FeatherField,
    InteractiveBackground,
)
from kairivum.ui.main_window import MainWindow


def _nearest(field: FeatherField, x: float, y: float):
    return min(field.strokes, key=lambda s: (s.x - x) ** 2 + (s.y - y) ** 2)


def test_grid_covers_area_with_offset_rows() -> None:
    field = FeatherField()
    field.resize(440, 640)
    assert field.strokes
    assert all(0 < s.x < 440 and 0 < s.y < 640 for s in field.strokes)
    rows = sorted({s.y for s in field.strokes})
    first_x = {y: min(s.x for s in field.strokes if s.y == y) for y in rows[:2]}
    assert first_x[rows[1]] - first_x[rows[0]] == 11.0


def test_strokes_rest_at_base_angle_without_cursor() -> None:
    field = FeatherField(reduced_motion=True)
    field.resize(200, 200)
    field.step(0.0, None)
    assert field.presence == 0.0
    assert all(math.isclose(s.angle, BASE_ANGLE + 0.18 * math.sin(s.x * 0.011 + s.y * 0.009))
               for s in field.strokes)
    assert all(s.influence == 0.0 for s in field.strokes)


def test_strokes_near_cursor_swirl_and_far_ones_do_not() -> None:
    field = FeatherField(reduced_motion=True)
    field.resize(600, 600)
    field.step(0.0, (300.0, 300.0))

    near = _nearest(field, 330.0, 300.0)
    far = _nearest(field, 20.0, 20.0)
    assert near.influence > 0.9
    assert far.influence < 0.01
    # A stroke to the right of the cursor turns tangential (pointing "down", +pi/2).
    assert abs(near.angle - math.pi / 2) < 0.3


def test_presence_eases_in_and_out_with_cursor() -> None:
    field = FeatherField()
    field.resize(200, 200)
    field.step(0.0, (100.0, 100.0))
    assert 0.0 < field.presence < 0.2
    for i in range(200):
        field.step(i * 33.0, (100.0, 100.0))
    assert field.presence > 0.99
    field.step(0.0, None)
    assert field.presence < 0.99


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
