"""Draggable, always-on-top rounded-rectangle floating timer widget.

Uses a monochrome rounded rectangle (confirmed owner decision in
``docs/decisions.md``), observes the single shared ``ApplicationController``,
and never creates its own countdown.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerSnapshot
from kairivum.infrastructure.settings import (
    SettingsService,
    clamp_position_to_screens,
    default_widget_position,
    qt_rects_to_tuples,
)


class FloatingWidget(QWidget):
    """Compact always-on-top rounded-rectangle floating countdown window."""

    CORNER_RADIUS = 14.0

    def __init__(
        self,
        controller: ApplicationController,
        settings: SettingsService,
        on_return_to_main: Callable[[], None],
        on_visibility_changed: Callable[[bool], None] | None = None,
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

        self._press_global_pos: QPoint | None = None
        self._window_start_pos: QPoint | None = None
        self._dragging = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setObjectName("floatingWidget")
        self.setWindowTitle("Kairivum")
        self.setAccessibleName("Kairivum floating timer widget")
        self.setMinimumSize(236, 116)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(6)

        self.countdown_label = QLabel("00:00", self)
        self.countdown_label.setObjectName("floatingCountdownLabel")
        self.countdown_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.countdown_label.setAccessibleName("Floating remaining countdown time")
        root.addWidget(self.countdown_label)

        self.meta_label = QLabel("Ready", self)
        self.meta_label.setObjectName("floatingMetaLabel")
        self.meta_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.meta_label)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(6)

        self.main_button = QPushButton("Main", self)
        self.main_button.setObjectName("floatingActionButton")
        self.main_button.setAccessibleName("Return to main window")
        self.main_button.clicked.connect(self._on_return_to_main)
        actions_row.addWidget(self.main_button)

        self.hide_button = QPushButton("Hide", self)
        self.hide_button.setObjectName("floatingActionButton")
        self.hide_button.setAccessibleName("Hide floating widget")
        self.hide_button.clicked.connect(self.hide)
        actions_row.addWidget(self.hide_button)

        root.addLayout(actions_row)

        self._controller.subscribe(self.apply_snapshot)
        self.apply_snapshot(self._controller.snapshot)
        self.restore_position()

    def apply_snapshot(self, snapshot: TimerSnapshot) -> None:
        self.countdown_label.setText(snapshot.formatted_remaining)
        state_text = snapshot.state.value.capitalize()
        if snapshot.task_name:
            display_task = (
                snapshot.task_name
                if len(snapshot.task_name) <= 22
                else f"{snapshot.task_name[:21]}…"
            )
            self.meta_label.setText(f"{display_task} · {state_text}")
        else:
            self.meta_label.setText(state_text)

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
                x, y = clamp_position_to_screens(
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
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QColor("#000000"))
        painter.setPen(QPen(QColor("#FFFFFF"), 1.0))
        painter.drawRoundedRect(rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
        painter.end()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(True)

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self.save_current_position()
        super().hideEvent(event)
        if self._on_visibility_changed is not None:
            self._on_visibility_changed(False)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.save_current_position()
        self._controller.unsubscribe(self.apply_snapshot)
        super().closeEvent(event)
