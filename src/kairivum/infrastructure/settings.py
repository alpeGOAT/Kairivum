"""Local preferences and window/widget geometry persistence via QSettings."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QSettings, QSize

from kairivum.domain.formatting import parse_duration_text

DEFAULT_DURATION_TEXT = "25:00"


@dataclass(frozen=True)
class RectTuple:
    """Pure geometry rectangle for testable screen-bounds validation."""

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


def clamp_position_to_screens(
    x: int,
    y: int,
    widget_width: int,
    widget_height: int,
    available_screens: Sequence[RectTuple],
) -> tuple[int, int]:
    """Ensure a saved floating-widget position lies within an available screen.

    If the widget's saved rectangle intersects any available screen, clamp it
    inside that screen. Otherwise (e.g., after monitor removal or DPI change),
    relocate it cleanly inside the first (primary) screen.
    """
    if not available_screens:
        return (x, y)

    w = max(1, widget_width)
    h = max(1, widget_height)

    target_screen = available_screens[0]
    best_overlap = 0

    for screen in available_screens:
        overlap_w = max(0, min(x + w, screen.right) - max(x, screen.x))
        overlap_h = max(0, min(y + h, screen.bottom) - max(y, screen.y))
        overlap_area = overlap_w * overlap_h
        if overlap_area > best_overlap:
            best_overlap = overlap_area
            target_screen = screen

    max_x = max(target_screen.x, target_screen.right - w)
    max_y = max(target_screen.y, target_screen.bottom - h)

    clamped_x = min(max(x, target_screen.x), max_x)
    clamped_y = min(max(y, target_screen.y), max_y)
    return (clamped_x, clamped_y)


def snap_position_to_screen_edges(
    x: int,
    y: int,
    widget_width: int,
    widget_height: int,
    available_screens: Sequence[RectTuple],
    *,
    snap_distance: int = 24,
    margin: int = 16,
) -> tuple[int, int]:
    """Clamp to screen bounds and snap neatly to edges/corners within ``snap_distance``."""
    cx, cy = clamp_position_to_screens(x, y, widget_width, widget_height, available_screens)
    if not available_screens:
        return (cx, cy)

    w = max(1, widget_width)
    h = max(1, widget_height)

    target_screen = available_screens[0]
    best_overlap = 0
    for screen in available_screens:
        overlap_w = max(0, min(cx + w, screen.right) - max(cx, screen.x))
        overlap_h = max(0, min(cy + h, screen.bottom) - max(cy, screen.y))
        overlap_area = overlap_w * overlap_h
        if overlap_area > best_overlap:
            best_overlap = overlap_area
            target_screen = screen

    left_target = target_screen.x + margin
    right_target = target_screen.right - w - margin
    if right_target >= left_target:
        if cx <= left_target + snap_distance:
            cx = left_target
        elif cx >= right_target - snap_distance:
            cx = right_target

    top_target = target_screen.y + margin
    bottom_target = target_screen.bottom - h - margin
    if bottom_target >= top_target:
        if cy <= top_target + snap_distance:
            cy = top_target
        elif cy >= bottom_target - snap_distance:
            cy = bottom_target

    return (cx, cy)


def default_widget_position(
    widget_size: QSize,
    available_screens: Sequence[RectTuple],
    margin: int = 24,
) -> tuple[int, int]:
    """Place the floating widget near the bottom-right corner of the primary screen."""
    if not available_screens:
        return (margin, margin)
    primary = available_screens[0]
    x = primary.right - widget_size.width() - margin
    y = primary.bottom - widget_size.height() - margin
    return clamp_position_to_screens(
        x, y, widget_size.width(), widget_size.height(), available_screens
    )


def qt_rects_to_tuples(rects: Sequence[QRect]) -> list[RectTuple]:
    return [RectTuple(r.x(), r.y(), r.width(), r.height()) for r in rects]


class SettingsService:
    """Persists small local preferences and widget geometry (never work history)."""

    KEY_WIDGET_X = "floating_widget/pos_x"
    KEY_WIDGET_Y = "floating_widget/pos_y"
    KEY_LAST_DURATION = "timer/last_duration"

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = (
            settings
            if settings is not None
            else QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "Kairivum", "Kairivum")
        )

    def save_widget_position(self, point: QPoint) -> None:
        self._settings.setValue(self.KEY_WIDGET_X, int(point.x()))
        self._settings.setValue(self.KEY_WIDGET_Y, int(point.y()))
        self._settings.sync()

    def load_widget_position(self) -> QPoint | None:
        raw_x = self._settings.value(self.KEY_WIDGET_X)
        raw_y = self._settings.value(self.KEY_WIDGET_Y)
        if raw_x is None or raw_y is None:
            return None
        try:
            return QPoint(int(raw_x), int(raw_y))
        except (TypeError, ValueError):
            return None

    def save_last_duration(self, duration_text: str) -> None:
        """Persist the last valid user-started countdown duration string."""
        cleaned = duration_text.strip()
        try:
            parse_duration_text(cleaned)
        except ValueError:
            return
        self._settings.setValue(self.KEY_LAST_DURATION, cleaned)
        self._settings.sync()

    def load_last_duration(self, default: str = DEFAULT_DURATION_TEXT) -> str:
        """Load the last valid countdown duration string, or ``default`` if unset/invalid."""
        raw = self._settings.value(self.KEY_LAST_DURATION)
        if not isinstance(raw, str):
            return default
        cleaned = raw.strip()
        try:
            parse_duration_text(cleaned)
        except ValueError:
            return default
        return cleaned
