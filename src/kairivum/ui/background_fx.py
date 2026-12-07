"""Interactive "feather field" background for the main window.

A grid of short white strokes that slowly sway and swirl around the mouse
cursor. Ported from the Kairivum design prototype (``Main.dc.html``, mode
"Tüy alanı") and kept monochrome: strokes near the cursor grow longer and
brighter instead of taking an accent colour.

The motion math lives in ``FeatherField`` (pure Python, testable without a
display); ``InteractiveBackground`` only polls the cursor and paints.
"""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QLineF, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QHideEvent, QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QWidget

SPACING = 22.0
BASE_ANGLE = -0.62
RADIUS = 105.0
HIGHLIGHT_THRESHOLD = 0.18
FRAME_INTERVAL_MS = 33
RUNNING_DIM = 0.45


def _wrap(angle: float) -> float:
    """Wrap an angle into (-pi, pi]."""
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass
class Stroke:
    x: float
    y: float
    angle: float = BASE_ANGLE
    influence: float = 0.0


@dataclass
class FeatherField:
    """Pure simulation state for the feather-field effect."""

    width: float = 0.0
    height: float = 0.0
    reduced_motion: bool = False
    strokes: list[Stroke] = field(default_factory=list)
    cursor_x: float = 0.0
    cursor_y: float = 0.0
    presence: float = 0.0

    def resize(self, width: float, height: float) -> None:
        """Rebuild the offset-row grid to cover a new area."""
        self.width, self.height = width, height
        self.strokes = []
        row = 0
        y = SPACING / 2
        while y < height:
            x = SPACING / 2 + (SPACING / 2 if row % 2 else 0.0)
            while x < width:
                self.strokes.append(Stroke(x, y))
                x += SPACING
            y += SPACING
            row += 1
        self.cursor_x, self.cursor_y = width / 2, height / 2

    def step(self, t_ms: float, cursor: tuple[float, float] | None) -> None:
        """Advance one frame; ``cursor`` is None when the mouse is outside."""
        follow = 1.0 if self.reduced_motion else 0.14
        fade = 1.0 if self.reduced_motion else 0.06
        settle = 1.0 if self.reduced_motion else 0.12
        if cursor is not None:
            self.cursor_x += (cursor[0] - self.cursor_x) * follow
            self.cursor_y += (cursor[1] - self.cursor_y) * follow
        self.presence += ((1.0 if cursor is not None else 0.0) - self.presence) * fade

        tt = 0.0 if self.reduced_motion else t_ms
        r2 = 2 * RADIUS * RADIUS
        cx, cy, p = self.cursor_x, self.cursor_y, self.presence
        for s in self.strokes:
            dx, dy = s.x - cx, s.y - cy
            f = p * math.exp(-(dx * dx + dy * dy) / r2)
            base = BASE_ANGLE + 0.18 * math.sin(tt * 0.0004 + s.x * 0.011 + s.y * 0.009)
            swirl = math.atan2(dy, dx) + math.pi / 2
            target = base + _wrap(swirl - base) * f
            s.angle += _wrap(target - s.angle) * settle
            s.influence = f


def system_prefers_reduced_motion() -> bool:
    """True when Windows "Show animations in Windows" is turned off."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        enabled = ctypes.c_bool(True)
        SPI_GETCLIENTAREAANIMATION = 0x1042
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
        )
        return bool(ok) and not enabled.value
    except Exception:
        return False


class InteractiveBackground(QWidget):
    """Black backdrop that paints the feather field behind its child widgets."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        intensity: float = 0.6,
        reduced_motion: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fxBackground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._intensity = max(0.0, min(1.0, intensity))
        self._running = False
        self._active = True
        self._level = 1.0
        self._t0 = time.monotonic()
        if reduced_motion is None:
            reduced_motion = system_prefers_reduced_motion()
        self.field = FeatherField(reduced_motion=reduced_motion)
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_INTERVAL_MS)
        self._timer.timeout.connect(self._advance)

    # --- state from the window -------------------------------------------
    def set_running(self, running: bool) -> None:
        """Dim the effect while a countdown runs so it does not distract."""
        self._running = running

    def set_active(self, active: bool) -> None:
        """Fade the effect out on tabs where it should not show."""
        self._active = active

    def target_level(self) -> float:
        if not self._active:
            return 0.0
        return self._intensity * (RUNNING_DIM if self._running else 1.0)

    @property
    def is_animating(self) -> bool:
        return self._timer.isActive()

    # --- frame loop ------------------------------------------------------
    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self.field.resize(self.width(), self.height())

    def _cursor_inside(self) -> tuple[float, float] | None:
        window = self.window()
        if window.isMinimized() or not window.isActiveWindow():
            return None
        pos = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(pos):
            return None
        return (float(pos.x()), float(pos.y()))

    def _advance(self) -> None:
        if self.window().isMinimized():
            return
        target = self.target_level()
        if self.field.reduced_motion:
            self._level = target
        else:
            self._level += (target - self._level) * 0.08
        if self._level < 0.005 and target == 0.0:
            if self._level != 0.0:
                self._level = 0.0
                self.update()
            return
        self.field.step((time.monotonic() - self._t0) * 1000.0, self._cursor_inside())
        # Only the slow ambient sway remains once the cursor has left: halve the frame rate.
        idle = self.field.presence < 0.01 and abs(target - self._level) < 0.01
        interval = FRAME_INTERVAL_MS * 2 if idle else FRAME_INTERVAL_MS
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        k = self._level
        if k <= 0.0:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        faint: list[QLineF] = []
        for s in self.field.strokes:
            f = s.influence
            half = (4.0 + 10.0 * f) / 2.0
            ca, sa = math.cos(s.angle) * half, math.sin(s.angle) * half
            line = QLineF(QPointF(s.x - ca, s.y - sa), QPointF(s.x + ca, s.y + sa))
            if f > HIGHLIGHT_THRESHOLD:
                alpha = min(1.0, (0.16 + 0.6 * f) * k)
                pen = QPen(QColor(255, 255, 255, int(alpha * 255)), 1.2)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                painter.setPen(pen)
                painter.drawLine(line)
            else:
                faint.append(line)

        if faint:
            pen = QPen(QColor(255, 255, 255, int(0.11 * k * 255)), 1.2)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawLines(faint)
