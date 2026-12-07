"""Draggable, always-on-top floating timer pill.

Layout: a drag grip, the countdown in Georgia lining/tabular numerals above a
task line with a status dot, a round white start/pause/resume button, and icon
buttons to open the main window or hide the widget. Kept monochrome apart from
the RGB border; observes the single shared ``ApplicationController`` and never
creates its own countdown.
"""

from __future__ import annotations

from collections.abc import Callable

import time

from PySide6.QtCore import QByteArray, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QGradient,
    QIcon,
    QLinearGradient,
    QPainterPath,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerSnapshot, TimerState
from kairivum.ui.background_fx import system_prefers_reduced_motion
from kairivum.infrastructure.settings import (
    SettingsService,
    clamp_position_to_screens,
    default_widget_position,
    qt_rects_to_tuples,
    snap_position_to_screen_edges,
)

FILL = "#0A0A0A"
TEXT = "#F4F2EE"
MUTED = "#9A9A9A"
GRIP = "#5A5A5A"

# Keyboard-style RGB "wave" border: a repeating rainbow flowing left to right.
RGB_WAVE_PERIOD_S = 4.0
RGB_FRAME_MS = 33
RGB_ALPHA_RUNNING = 1.0
RGB_ALPHA_IDLE = 0.55
RGB_HUE_STOPS = 6


def rgb_wave_colors(alpha: float) -> list[tuple[float, QColor]]:
    """Gradient stops for one rainbow cycle (first and last hue are equal so it tiles)."""
    stops = []
    for i in range(RGB_HUE_STOPS + 1):
        position = i / RGB_HUE_STOPS
        color = QColor.fromHsvF((position % 1.0), 0.85, 1.0, alpha)
        stops.append((position, color))
    return stops


def rgb_wave_offset(elapsed_s: float, width: float) -> float:
    """Horizontal shift of the repeating gradient after ``elapsed_s`` seconds."""
    return (elapsed_s / RGB_WAVE_PERIOD_S % 1.0) * width


_ICON_PAUSE = '<path d="M9 6v12M15 6v12" stroke-width="2"/>'
_ICON_PLAY = '<path d="M8.5 5.5v13l10.5-6.5z" fill="currentColor" stroke-width="1.5"/>'
_ICON_OPEN_MAIN = (
    '<path d="M14 4h6v6M20 4l-8 8M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7'
    'a1 1 0 0 1 1-1h5" stroke-width="1.5"/>'
)
_ICON_CLOSE = '<path d="M6 6l12 12M18 6L6 18" stroke-width="1.5"/>'


def _svg_icon(body: str, color: str, size: int) -> QIcon:
    """Render a 24x24 stroke icon in ``color`` at 1x and 2x for crisp HiDPI."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
        f"{body.replace('currentColor', color)}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = QIcon()
    for scale in (1, 2):
        pixmap = QPixmap(size * scale, size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        icon.addPixmap(pixmap)
    return icon


def countdown_font(pixel_size: int) -> QFont:
    """Georgia with lining, tabular numerals so digits sit level and never jitter."""
    font = QFont("Georgia")
    font.setPixelSize(pixel_size)
    font.setFeature(QFont.Tag("lnum"), 1)
    font.setFeature(QFont.Tag("tnum"), 1)
    return font


class _DragGrip(QWidget):
    """Six-dot grip that signals the widget can be dragged."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 44)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Drag to move")

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(GRIP))
        for row in range(3):
            for col in range(2):
                painter.drawEllipse(QRectF(3.0 + col * 7, 13.5 + row * 7, 3, 3))
        painter.end()


class _CountdownText(QWidget):
    """Countdown drawn directly so the global QSS font cannot override Georgia's
    lining/tabular numeral features."""

    def __init__(self, pixel_size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._pixel_size = pixel_size
        self._font = countdown_font(pixel_size)
        self._update_height()

    def _update_height(self) -> None:
        metrics = QFontMetrics(self._font)
        tight = metrics.tightBoundingRect(self._text or "00:00")
        target_h = max(16, tight.height() + 4)
        if self.height() != target_h:
            self.setFixedHeight(target_h)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self._text = text
        self.setAccessibleDescription(text)
        self._fit()

    def setPixelSize(self, pixel_size: int) -> None:
        self._pixel_size = pixel_size
        self._fit()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Use the requested size, shrinking only if the text would not fit
        (e.g. a machine without Georgia falls back to a wider face)."""
        size = self._pixel_size
        font = countdown_font(size)
        available = self.width()
        if self._text and available > 0:
            advance = QFontMetrics(font).horizontalAdvance(self._text)
            while advance > available and size > 12:
                size -= 1
                font = countdown_font(size)
                advance = QFontMetrics(font).horizontalAdvance(self._text)
        self._font = font
        self._update_height()
        self.update()

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self._font)
        return QSize(metrics.horizontalAdvance(self._text), self.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self._font)
        painter.setPen(QColor(TEXT))
        metrics = QFontMetrics(self._font)
        tight = metrics.tightBoundingRect(self._text or "00:00")
        baseline = (self.height() - tight.height()) / 2.0 - tight.top()
        painter.drawText(QPointF(0.0, baseline), self._text)
        painter.end()


class _TaskLine(QWidget):
    """Status dot followed by the task name (or state), elided to fit."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._dot = QColor(MUTED)
        self._font = QFont("Segoe UI")
        self._font.setPixelSize(12)
        self.setFixedHeight(QFontMetrics(self._font).height())

    def set_content(self, text: str, dot_color: str) -> None:
        self._text = text
        self._dot = QColor(dot_color)
        self.setToolTip(text)
        self.update()

    def text(self) -> str:
        return self._text

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        metrics = QFontMetrics(self._font)
        baseline = (self.height() + metrics.ascent() - metrics.descent()) / 2.0
        cy = baseline - metrics.capHeight() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._dot)
        painter.drawEllipse(QRectF(2.0, cy - 3.0, 6.0, 6.0))
        painter.setFont(self._font)
        painter.setPen(QColor(MUTED))
        text_left = 14
        elided = metrics.elidedText(
            self._text, Qt.TextElideMode.ElideRight, max(0, self.width() - text_left)
        )
        painter.drawText(
            QRectF(text_left, 0, self.width() - text_left, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided,
        )
        painter.end()


class FloatingWidget(QWidget):
    """Compact always-on-top floating countdown pill."""

    CORNER_RADIUS = 20.0
    FIXED_SIZE = QSize(360, 96)
    COUNTDOWN_PX = 40
    COUNTDOWN_LONG_PX = 30

    def __init__(
        self,
        controller: ApplicationController,
        settings: SettingsService,
        on_return_to_main: Callable[[], None],
        on_visibility_changed: Callable[[bool], None] | None = None,
        on_button_sound: Callable[..., object] | None = None,
        on_start: Callable[[], object] | None = None,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool,
        )
        self._controller = controller
        self._settings = settings
        self._on_return_to_main = on_return_to_main
        self._on_visibility_changed = on_visibility_changed
        self._on_button_sound = on_button_sound
        self._on_start = on_start
        self._running = False
        self._reduced_motion = system_prefers_reduced_motion()
        self._wave_t0 = time.monotonic()
        self._wave_timer = QTimer(self)
        self._wave_timer.setInterval(RGB_FRAME_MS)
        self._wave_timer.timeout.connect(self.update)

        self._press_global_pos: QPoint | None = None
        self._window_start_pos: QPoint | None = None
        self._dragging = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("floatingWidget")
        self.setWindowTitle("Kairivum")
        self.setAccessibleName("Kairivum floating timer widget")
        self.setFixedSize(self.FIXED_SIZE)

        self._icon_pause = _svg_icon(_ICON_PAUSE, FILL, 16)
        self._icon_play = _svg_icon(_ICON_PLAY, FILL, 16)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 10, 0)
        row.setSpacing(6)

        self.grip = _DragGrip(self)
        row.addWidget(self.grip, alignment=Qt.AlignmentFlag.AlignVCenter)

        text_column = QVBoxLayout()
        text_column.setContentsMargins(4, 0, 0, 0)
        text_column.setSpacing(4)
        text_column.addStretch(1)

        self.countdown_label = _CountdownText(self.COUNTDOWN_PX, self)
        self.countdown_label.setObjectName("floatingCountdownLabel")
        self.countdown_label.setAccessibleName("Floating remaining countdown time")
        text_column.addWidget(self.countdown_label)

        self.task_line = _TaskLine(self)
        self.task_line.setAccessibleName("Task and timer status")
        text_column.addWidget(self.task_line)
        text_column.addStretch(1)
        row.addLayout(text_column, stretch=1)

        self.toggle_button = QPushButton(self)
        self.toggle_button.setObjectName("floatingPrimaryButton")
        self.toggle_button.setIconSize(QSize(16, 16))
        self.toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_button.setFixedSize(44, 44)
        self.toggle_button.clicked.connect(self._on_toggle_clicked)
        row.addWidget(self.toggle_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)

        self.main_button = QPushButton(self)
        self.main_button.setObjectName("floatingIconButton")
        self.main_button.setIcon(_svg_icon(_ICON_OPEN_MAIN, MUTED, 18))
        self.main_button.setIconSize(QSize(18, 18))
        self.main_button.setToolTip("Open main window")
        self.main_button.setAccessibleName("Return to main window")
        self.main_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.main_button.setFixedSize(44, 44)
        self.main_button.clicked.connect(self._on_return_to_main)
        actions.addWidget(self.main_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.hide_button = QPushButton(self)
        self.hide_button.setObjectName("floatingIconButton")
        self.hide_button.setIcon(_svg_icon(_ICON_CLOSE, MUTED, 18))
        self.hide_button.setIconSize(QSize(18, 18))
        self.hide_button.setToolTip("Hide widget")
        self.hide_button.setAccessibleName("Hide floating widget")
        self.hide_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide_button.setFixedSize(44, 44)
        self.hide_button.clicked.connect(self.hide)
        actions.addWidget(self.hide_button, alignment=Qt.AlignmentFlag.AlignVCenter)

        row.addLayout(actions)

        self._controller.subscribe(self.apply_snapshot)
        self.apply_snapshot(self._controller.snapshot)
        self.restore_position()

    def apply_snapshot(self, snapshot: TimerSnapshot) -> None:
        text = snapshot.formatted_remaining
        self.countdown_label.setText(text)
        self.countdown_label.setPixelSize(
            self.COUNTDOWN_LONG_PX if len(text) > 5 else self.COUNTDOWN_PX
        )

        running = snapshot.state is TimerState.RUNNING
        paused = snapshot.state is TimerState.PAUSED
        if running != self._running:
            self._running = running
            self.update()
        # The task name alone when set (as in the design); state otherwise.
        # The dot carries the state: white while running, grey otherwise.
        line = snapshot.task_name or snapshot.state.value.capitalize()
        self.task_line.set_content(line, TEXT if running else GRIP)

        # Always visible: pause while running, resume while paused, and start a
        # new session otherwise (idle / completed / stopped).
        self.toggle_button.setIcon(self._icon_pause if running else self._icon_play)
        if running:
            tooltip, name = "Pause", "Pause countdown"
        elif paused:
            tooltip, name = "Resume", "Resume countdown"
        else:
            tooltip, name = "Start", "Start countdown"
        self.toggle_button.setToolTip(tooltip)
        self.toggle_button.setAccessibleName(name)

    def _on_toggle_clicked(self) -> None:
        state = self._controller.snapshot.state
        if state is TimerState.RUNNING:
            self._controller.pause()
            is_start = False
        elif state is TimerState.PAUSED:
            self._controller.resume()
            is_start = True
        else:
            self._start_new_session()
            return
        if self._on_button_sound is not None:
            try:
                self._on_button_sound(is_start=is_start)
            except Exception:
                pass

    def _start_new_session(self) -> None:
        """Start through the owner (main window: its Duration/Task fields, saved
        duration and click sound); without one, reuse the last saved duration."""
        if self._on_start is not None:
            self._on_start()
            return
        if self._controller.start_from_text(self._settings.load_last_duration()):
            if self._on_button_sound is not None:
                try:
                    self._on_button_sound(is_start=True)
                except Exception:
                    pass

    def restore_position(self) -> None:
        """Restore saved position and clamp into currently available screen bounds."""
        screens = self._available_screen_rects()
        saved = self._settings.load_widget_position()
        if saved is not None:
            x, y = clamp_position_to_screens(
                saved.x(), saved.y(), self.width(), self.height(), screens
            )
        else:
            x, y = default_widget_position(self.size(), screens)
        self.move(x, y)

    def save_current_position(self) -> None:
        self._settings.save_widget_position(self.pos())

    def _available_screen_rects(self):
        return qt_rects_to_tuples([s.availableGeometry() for s in QGuiApplication.screens()])

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, QPushButton):
                self._press_global_pos = event.globalPosition().toPoint()
                self._window_start_pos = self.pos()
                self._dragging = False
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._press_global_pos is not None
            and self._window_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            delta = event.globalPosition().toPoint() - self._press_global_pos
            if not self._dragging and delta.manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
            if self._dragging:
                self.move(self._window_start_pos + delta)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._press_global_pos is not None:
            was_dragging = self._dragging
            self._press_global_pos = None
            self._window_start_pos = None
            self._dragging = False
            if was_dragging:
                screens = self._available_screen_rects()
                x, y = snap_position_to_screen_edges(
                    self.x(), self.y(), self.width(), self.height(), screens
                )
                self.move(x, y)
                self.save_current_position()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect())
        pill = QPainterPath()
        pill.addRoundedRect(outer, self.CORNER_RADIUS, self.CORNER_RADIUS)
        painter.fillPath(pill, QColor(FILL))

        width = outer.width()
        elapsed = 0.0 if self._reduced_motion else time.monotonic() - self._wave_t0
        offset = rgb_wave_offset(elapsed, width)
        alpha = RGB_ALPHA_RUNNING if self._running else RGB_ALPHA_IDLE

        def wave(stop_alpha: float) -> QLinearGradient:
            gradient = QLinearGradient(QPointF(offset, 0), QPointF(offset + width, 0))
            gradient.setSpread(QGradient.Spread.RepeatSpread)
            for position, color in rgb_wave_colors(stop_alpha):
                gradient.setColorAt(position, color)
            return gradient

        # Soft inner glow: a wide stroke clipped to the inside of the pill.
        painter.save()
        painter.setClipPath(pill)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(wave(alpha * 0.16), 10.0))
        painter.drawPath(pill)
        painter.restore()

        # Crisp 2 px RGB edge.
        edge = outer.adjusted(1.0, 1.0, -1.0, -1.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(wave(alpha), 2.0))
        painter.drawRoundedRect(edge, self.CORNER_RADIUS - 1, self.CORNER_RADIUS - 1)
        painter.end()

    @property
    def is_wave_animating(self) -> bool:
        return self._wave_timer.isActive()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if not self._reduced_motion:
            self._wave_timer.start()
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(True)

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self._wave_timer.stop()
        self.save_current_position()
        super().hideEvent(event)
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(False)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.save_current_position()
        self._controller.unsubscribe(self.apply_snapshot)
        super().closeEvent(event)
