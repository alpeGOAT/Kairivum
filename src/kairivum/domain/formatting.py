"""Duration parsing, integer ceiling rounding, and display formatting rules."""

from __future__ import annotations

NS_PER_SECOND = 1_000_000_000
MAX_DURATION_SECONDS = 99 * 3600 + 59 * 60 + 59  # 99:59:59 (359,999 seconds)


def ceil_remaining_seconds(remaining_ns: int) -> int:
    """Return the ceiling of positive remaining nanoseconds as whole seconds.

    Uses integer arithmetic so zero is displayed only when ``remaining_ns <= 0``.
    """
    if remaining_ns <= 0:
        return 0
    return (remaining_ns + NS_PER_SECOND - 1) // NS_PER_SECOND


def format_remaining(displayed_seconds: int) -> str:
    """Format displayed remaining seconds as ``MM:SS`` below 1 hour and ``HH:MM:SS`` at/above 1 hour.

    Never wraps at 24 hours; uses at least two hour digits when hours >= 1.
    """
    clamped = max(0, int(displayed_seconds))
    hours, remainder = divmod(clamped, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def format_remaining_ns(remaining_ns: int) -> str:
    """Round remaining nanoseconds upward and format using the displayed seconds."""
    return format_remaining(ceil_remaining_seconds(remaining_ns))


def parse_duration_text(raw: str) -> int:
    """Parse user duration input into positive whole seconds.

    Accepted formats:
    - ``M`` (whole minutes, e.g. ``25`` -> 1500s)
    - ``MM:SS`` (e.g. ``25:00`` -> 1500s, ``0:45`` -> 45s)
    - ``HH:MM:SS`` (e.g. ``1:30:00`` -> 5400s, ``25:00:00`` -> 90000s)

    Raises ``ValueError`` for empty, non-numeric, negative, out-of-range, or zero durations.
    """
    text = raw.strip()
    if not text:
        raise ValueError("Enter a duration (for example, 25:00, 1:30:00, or 25).")

    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError("Use minutes, MM:SS, or HH:MM:SS format.")

    if any(not part.isdigit() for part in parts):
        raise ValueError("Duration must contain only positive numbers and colons.")

    values = [int(part) for part in parts]

    if len(values) == 1:
        total_seconds = values[0] * 60
    elif len(values) == 2:
        minutes, seconds = values
        if seconds >= 60:
            raise ValueError("Seconds must be between 00 and 59.")
        total_seconds = minutes * 60 + seconds
    else:
        hours, minutes, seconds = values
        if minutes >= 60 or seconds >= 60:
            raise ValueError("Minutes and seconds must be between 00 and 59.")
        total_seconds = hours * 3600 + minutes * 60 + seconds

    if total_seconds <= 0:
        raise ValueError("Duration must be greater than zero.")

    if total_seconds > MAX_DURATION_SECONDS:
        raise ValueError("Duration cannot exceed 99:59:59.")

    return total_seconds
