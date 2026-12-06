"""Local preferences and window/widget geometry persistence via QSettings."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QSettings, QSize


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
