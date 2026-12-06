"""Injectable clock abstraction for deterministic timing and tests."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Protocol


class Clock(Protocol):
    """Source of monotonic time for elapsed tracking and UTC wall time for metadata."""

    def monotonic_ns(self) -> int:
        """Return monotonic time in nanoseconds."""
        ...

    def now_utc(self) -> datetime:
        """Return current timezone-aware UTC datetime."""
        ...


class SystemClock:
    """Default production clock backed by Python's monotonic and UTC clocks."""

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()

    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)
