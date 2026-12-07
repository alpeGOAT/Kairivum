"""Interactive monochrome dot-field background for the main window.

A lightweight offset grid of small white dots that brighten, gently expand,
and drift with the mouse cursor's velocity. Kept monochrome on pure black and
batched into a small number of ``QPainter.drawPoints`` calls per frame for
minimal CPU overhead.

The motion math lives in ``DotField`` (pure Python, testable without a
display); ``InteractiveBackground`` only polls the cursor and paints.
"""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QHideEvent, QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QWidget

SPACING = 22.0
RADIUS = 105.0
HIGHLIGHT_THRESHOLD = 0.12
HIGHLIGHT_BUCKETS = 6
FRAME_INTERVAL_MS = 33
IDLE_POLL_MS = 100
DEFAULT_INTENSITY = 0.82
RUNNING_DIM = 0.55
SPEED_REF_PX_PER_SEC = 1350.0
SPEED_RADIUS_BOOST = 0.55
DOT_BASE_SIZE = 2.0
DOT_MAX_GROWTH = 2.4
SCALE_REF_DIM = 760.0
MIN_SCALE = 0.62


@dataclass(slots=True)
class Dot:
    x: float
    y: float
    ox: float = 0.0
    oy: float = 0.0
    influence: float = 0.0
    energy: float = 0.0


@dataclass
class DotField:
    """Pure simulation state for the interactive dot-field effect."""

    width: float = 0.0
    height: float = 0.0
    reduced_motion: bool = False
    scale: float = 1.0
    dots: list[Dot] = field(default_factory=list)
    cursor_x: float = 0.0
    cursor_y: float = 0.0
    presence: float = 0.0
    speed: float = 0.0
    vel_x: float = 0.0
    vel_y: float = 0.0
    _last_cursor: tuple[float, float] | None = field(default=None, repr=False)
    _last_t_ms: float | None = field(default=None, repr=False)

    @property
    def spacing(self) -> float:
        return SPACING * self.scale

    @property
    def radius(self) -> float:
        return RADIUS * self.scale

    def resize(self, width: float, height: float) -> None:
        """Rebuild the offset-row grid to cover a new area."""
        if width == self.width and height == self.height and self.dots:
            return
        self.width, self.height = width, height
        min_dim = min(width, height)
        self.scale = max(MIN_SCALE, min(1.0, min_dim / SCALE_REF_DIM)) if min_dim > 0 else 1.0
        step = self.spacing
        self.dots = []
        row = 0
        y = step / 2
        while y < height:
            x = step / 2 + (step / 2 if row % 2 else 0.0)
            while x < width:
                self.dots.append(Dot(x, y))
                x += step
            y += step
            row += 1
        self.cursor_x, self.cursor_y = width / 2, height / 2
        self._last_cursor = None

    def step(self, t_ms: float, cursor: tuple[float, float] | None) -> bool:
        """Advance one frame; returns True if visual state changed."""
        if self._last_t_ms is None:
            dt_ms = 0.0
        else:
            dt_ms = max(0.0, t_ms - self._last_t_ms)
        self._last_t_ms = t_ms

        prev_presence = self.presence
        prev_speed = self.speed
        prev_cx, prev_cy = self.cursor_x, self.cursor_y

        if self.reduced_motion:
            self.speed = 0.0
            self.vel_x = 0.0
            self.vel_y = 0.0
            self._last_cursor = cursor
        else:
            if cursor is not None and self._last_cursor is not None:
                raw_dx = cursor[0] - self._last_cursor[0]
                raw_dy = cursor[1] - self._last_cursor[1]
                dt_vel = dt_ms if dt_ms > 0.0 else float(FRAME_INTERVAL_MS)
                scale = 1000.0 / dt_vel
                inst_vx = raw_dx * scale
                inst_vy = raw_dy * scale
                inst_speed = min(1.0, math.hypot(inst_vx, inst_vy) / SPEED_REF_PX_PER_SEC)
                self.vel_x += (inst_vx - self.vel_x) * 0.32
                self.vel_y += (inst_vy - self.vel_y) * 0.32
            else:
                inst_speed = 0.0
                self.vel_x *= 0.86
                self.vel_y *= 0.86
            rate = 0.38 if inst_speed > self.speed else 0.12
            self.speed += (inst_speed - self.speed) * rate
            if self.speed < 1e-4:
                self.speed = 0.0
            self._last_cursor = cursor

        spd = self.speed
        follow = 1.0 if self.reduced_motion else (0.16 + 0.28 * spd)
        if self.reduced_motion:
            fade = 1.0
        elif cursor is not None:
            fade = 0.14 + 0.32 * spd
        else:
            fade = 0.06
        settle = 1.0 if self.reduced_motion else (0.16 + 0.24 * spd)

        if cursor is not None:
            if self.presence < 0.02:
                self.cursor_x, self.cursor_y = cursor
            else:
                self.cursor_x += (cursor[0] - self.cursor_x) * follow
                self.cursor_y += (cursor[1] - self.cursor_y) * follow
        self.presence += ((1.0 if cursor is not None else 0.0) - self.presence) * fade
        if self.presence < 1e-4 and cursor is None:
            self.presence = 0.0

        eff_radius = self.radius * (1.0 + SPEED_RADIUS_BOOST * spd)
        inv_r2 = 1.0 / (2.0 * eff_radius * eff_radius)
        cutoff_sq = 9.0 * eff_radius * eff_radius
        cx, cy, p = self.cursor_x, self.cursor_y, self.presence
        s = self.scale

        vel_mag = math.hypot(self.vel_x, self.vel_y) if spd > 0.02 else 0.0
        if vel_mag > 1.0:
            flow_scale = (6.5 * s * spd) / vel_mag
            flow_x = self.vel_x * flow_scale
            flow_y = self.vel_y * flow_scale
        else:
            flow_x = 0.0
            flow_y = 0.0

        changed = (
            abs(self.presence - prev_presence) > 1e-4
            or abs(self.speed - prev_speed) > 1e-4
            or abs(self.cursor_x - prev_cx) > 0.05
            or abs(self.cursor_y - prev_cy) > 0.05
        )

        reduced = self.reduced_motion
        exp = math.exp
        sqrt = math.sqrt
        for d in self.dots:
            dx = d.x - cx
            dy = d.y - cy
            dist_sq = dx * dx + dy * dy
            if p > 0.001 and dist_sq < cutoff_sq:
                f = p * exp(-dist_sq * inv_r2)
            else:
                f = 0.0

            if reduced:
                if d.influence != f or d.energy != 0.0 or d.ox != 0.0 or d.oy != 0.0:
                    d.influence = f
                    d.energy = 0.0
                    d.ox = 0.0
                    d.oy = 0.0
                    changed = True
                continue

            if f == 0.0 and d.influence == 0.0 and d.energy == 0.0 and d.ox == 0.0 and d.oy == 0.0:
                continue

            prev_inf = d.influence
            prev_en = d.energy
            if f >= d.influence:
                d.influence = f
            else:
                d.influence += (f - d.influence) * 0.22
                if d.influence < 1e-4:
                    d.influence = 0.0

            inst_energy = f * spd
            if inst_energy >= d.energy:
                d.energy = inst_energy
            else:
                d.energy *= 0.88
                if d.energy < 1e-4:
                    d.energy = 0.0

            if f > 0.001:
                inv_dist = 1.0 / (sqrt(dist_sq) + 12.0 * s)
                tx = dx * inv_dist * (3.0 * s * f) + flow_x * f
                ty = dy * inv_dist * (3.0 * s * f) + flow_y * f
            else:
                tx = 0.0
                ty = 0.0

            prev_ox, prev_oy = d.ox, d.oy
            d.ox += (tx - d.ox) * settle
            d.oy += (ty - d.oy) * settle
            if abs(d.ox) < 0.02 and tx == 0.0:
                d.ox = 0.0
            if abs(d.oy) < 0.02 and ty == 0.0:
                d.oy = 0.0

            if (
                abs(d.influence - prev_inf) > 1e-4
                or abs(d.energy - prev_en) > 1e-4
                or abs(d.ox - prev_ox) > 0.02
                or abs(d.oy - prev_oy) > 0.02
            ):
                changed = True

        return changed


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
    """Black backdrop that paints the monochrome dot field behind child widgets."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        intensity: float = DEFAULT_INTENSITY,
        reduced_motion: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fxBackground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._intensity = max(0.0, min(1.0, intensity))
        self._running = False
        self._active = True
        self._level = self._intensity
        self._t0 = time.monotonic()
        if reduced_motion is None:
            reduced_motion = system_prefers_reduced_motion()
        self.field = DotField(reduced_motion=reduced_motion)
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
        prev_level = self._level
        if self.field.reduced_motion:
            self._level = target
        else:
            self._level += (target - self._level) * 0.08
        if self._level < 0.005 and target == 0.0:
            if self._level != 0.0:
                self._level = 0.0
                self.update()
            return

        level_changed = abs(self._level - prev_level) > 1e-4
        field_changed = self.field.step(
            (time.monotonic() - self._t0) * 1000.0, self._cursor_inside()
        )
        idle = not field_changed and not level_changed and self.field.speed < 0.01
        interval = IDLE_POLL_MS if idle else FRAME_INTERVAL_MS
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        if field_changed or level_changed:
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        k = self._level
        if k <= 0.0:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        spd = self.field.speed
        base_alpha = 0.22 + 0.08 * spd
        ambient: list[QPointF] = []
        buckets: list[list[QPointF]] = [[] for _ in range(HIGHLIGHT_BUCKETS)]
        span = 1.0 - HIGHLIGHT_THRESHOLD

        for d in self.field.dots:
            glow = 0.72 * d.influence + 0.55 * d.energy
            if glow > 1.0:
                glow = 1.0
            pt = QPointF(d.x + d.ox, d.y + d.oy)
            if glow > HIGHLIGHT_THRESHOLD:
                idx = int(((glow - HIGHLIGHT_THRESHOLD) / span) * HIGHLIGHT_BUCKETS)
                if idx >= HIGHLIGHT_BUCKETS:
                    idx = HIGHLIGHT_BUCKETS - 1
                buckets[idx].append(pt)
            else:
                ambient.append(pt)

        dot_base = DOT_BASE_SIZE * self.field.scale
        dot_growth = DOT_MAX_GROWTH * self.field.scale

        if ambient:
            pen = QPen(
                QColor(255, 255, 255, int(min(1.0, base_alpha * k) * 255)),
                dot_base,
            )
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(ambient)

        for idx, pts in enumerate(buckets):
            if not pts:
                continue
            t = (idx + 0.5) / HIGHLIGHT_BUCKETS
            alpha = min(1.0, (base_alpha + 0.96 * t) * k)
            size = dot_base + dot_growth * t
            pen = QPen(QColor(255, 255, 255, int(alpha * 255)), size)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(pts)
