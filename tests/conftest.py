"""Shared pytest fixtures for Kairivum tests."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

# Use offscreen Qt platform during automated test runs unless overridden.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeClock:
    """Deterministic test clock implementing the ``Clock`` protocol."""

    def __init__(self, start_ns: int = 0) -> None:
        self._monotonic_ns = start_ns
        self._now_utc = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    def monotonic_ns(self) -> int:
        return self._monotonic_ns

    def now_utc(self) -> datetime:
        return self._now_utc

    def advance_ns(self, delta_ns: int) -> None:
        self._monotonic_ns += delta_ns
        self._now_utc += timedelta(microseconds=delta_ns / 1_000)

    def advance_seconds(self, seconds: float) -> None:
        self.advance_ns(int(round(seconds * 1_000_000_000)))

    def shift_wall_clock(self, delta: timedelta) -> None:
        """Simulate manual wall-clock, DST, or timezone jumps without moving monotonic time."""
        self._now_utc += delta


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app
