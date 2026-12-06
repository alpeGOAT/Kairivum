"""Phase 1 foundation tests: imports, formatting, validation, resources, controller."""

from __future__ import annotations

import pytest

import kairivum
from kairivum.application.controller import ApplicationController
from kairivum.domain.clock import SystemClock
from kairivum.domain.formatting import (
    ceil_remaining_seconds,
    format_remaining,
    format_remaining_ns,
    parse_duration_text,
)
from kairivum.domain.models import TimerState
from kairivum.infrastructure.resources import find_optional_asset, load_stylesheet


def test_package_imports_and_clock() -> None:
    assert kairivum.__version__
    clock = SystemClock()
    assert isinstance(clock.monotonic_ns(), int)
    assert clock.now_utc().tzinfo is not None


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "00:00"),
        (1, "00:01"),
        (59, "00:59"),
        (60, "01:00"),
        (3599, "59:59"),
        (3600, "01:00:00"),
        (3661, "01:01:01"),
        (90000, "25:00:00"),
        (360000, "100:00:00"),
        (-10, "00:00"),
    ],
)
def test_format_remaining_rules(seconds: int, expected: str) -> None:
    assert format_remaining(seconds) == expected


@pytest.mark.parametrize(
    ("remaining_ns", "expected_seconds", "expected_text"),
    [
        (0, 0, "00:00"),
        (1, 1, "00:01"),
        (999_999_999, 1, "00:01"),
        (1_000_000_000, 1, "00:01"),
        (47_600_000_000, 48, "00:48"),
        (3599_000_000_000, 3599, "59:59"),
        (3599_000_000_001, 3600, "01:00:00"),
    ],
)
def test_ceil_remaining_and_formatting(
    remaining_ns: int, expected_seconds: int, expected_text: str
) -> None:
    assert ceil_remaining_seconds(remaining_ns) == expected_seconds
    assert format_remaining_ns(remaining_ns) == expected_text


@pytest.mark.parametrize(
    ("raw", "expected_seconds"),
    [
        ("25", 1500),
        ("25:00", 1500),
        ("0:45", 45),
        ("1:00:00", 3600),
        ("01:30:05", 5405),
        ("25:00:00", 90000),
        ("99:59:59", 359999),
        ("  10  ", 600),
    ],
)
def test_parse_duration_valid(raw: str, expected_seconds: int) -> None:
    assert parse_duration_text(raw) == expected_seconds


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "0",
        "00:00",
        "0:00:00",
        "-5",
        "abc",
        "1:60",
        "1:60:00",
        "1:2:3:4",
        "12.5",
        "100:00:00",
        "6000",
    ],
)
def test_parse_duration_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_duration_text(raw)


def test_branding_assets_found_and_missing_optional_assets_tolerated() -> None:
    assert find_optional_asset("branding", "kairivum.ico") is not None
    assert (
        find_optional_asset("branding", "kairivum-lockup-horizontal-white-transparent.svg")
        is not None
    )
    assert find_optional_asset("branding", "nonexistent-asset.svg") is None
    assert find_optional_asset("sounds", "complete.wav") is None


def test_stylesheet_loads_monochrome_baseline() -> None:
    qss = load_stylesheet()
    assert "#000000" in qss
    assert "#FFFFFF" in qss


def test_controller_allows_empty_task_name_and_handles_invalid_duration(fake_clock) -> None:
    controller = ApplicationController(clock=fake_clock)

    assert controller.start_from_text("invalid", task_name="Focus") is False
    assert controller.snapshot.state is TimerState.IDLE
    assert controller.snapshot.is_error is True

    assert controller.start_from_text("25:00", task_name="") is True
    assert controller.snapshot.state is TimerState.RUNNING
    assert controller.snapshot.formatted_remaining == "25:00"
    assert controller.snapshot.task_name == ""
    assert controller.snapshot.is_error is False

    fake_clock.advance_seconds(10)
    controller.pause()
    assert controller.snapshot.state is TimerState.PAUSED
    assert controller.snapshot.formatted_remaining == "24:50"

    controller.resume()
    assert controller.snapshot.state is TimerState.RUNNING

    controller.reset()
    assert controller.snapshot.state is TimerState.IDLE
    assert controller.snapshot.formatted_remaining == "25:00"

    assert controller.start_from_text("1:00:00", task_name="Deep work") is True
    assert controller.snapshot.formatted_remaining == "01:00:00"
    fake_clock.advance_seconds(15)
    controller.stop()
    assert controller.snapshot.state is TimerState.STOPPED
    assert controller.snapshot.formatted_remaining == "59:45"
