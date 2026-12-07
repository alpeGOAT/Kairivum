"""Main window observing the shared ``ApplicationController`` and local history/statistics."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QMouseEvent, QResizeEvent
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from kairivum.application.controller import ApplicationController
from kairivum.application.statistics import StatisticsService
from kairivum.domain.formatting import format_remaining, parse_duration_text
from kairivum.domain.models import TimerSnapshot, TimerState
from kairivum.infrastructure.resources import find_optional_asset
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.ui.background_fx import InteractiveBackground
from kairivum.ui.history_view import HistoryView
from kairivum.ui.statistics_view import StatisticsView


class _ClickableBrandSvg(QSvgWidget):
    """Clickable header brand SVG that triggers timer reset."""

    def __init__(self, path: str, on_click: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(path, parent)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to reset timer")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)


class _ClickableWordmark(QLabel):
    """Fallback clickable text wordmark when SVG asset is missing."""

    def __init__(self, text: str, on_click: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to reset timer")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Main desktop window observing the shared ``ApplicationController``."""

    def __init__(
        self,
        controller: ApplicationController,
        *,
        repository: SessionRepository | None = None,
        statistics: StatisticsService | None = None,
        on_toggle_widget: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        on_button_sound: Callable[..., object] | None = None,
        hide_to_tray_on_close: bool = False,
        confirm_clear_history: Callable[[int], bool] | None = None,
    ) -> None:
        super().__init__()
        self._controller = controller
        self._on_button_sound = on_button_sound
        self._hide_to_tray_on_close = hide_to_tray_on_close
        self._allow_close = False

        self.setWindowTitle("Kairivum")
        self.setMinimumSize(480, 440)

        icon_path = find_optional_asset("branding", "kairivum.ico")
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))

        # Interactive feather-field backdrop; Timer-tab containers stay transparent over it
        central = InteractiveBackground(self)
        self.background_fx = central
        self.setCentralWidget(central)

        # Centered responsive column so maximized windows stay balanced and focused
        shell = QHBoxLayout(central)
        shell.setContentsMargins(24, 20, 24, 20)
        shell.setSpacing(0)
        shell.addStretch(1)

        content_container = QWidget(central)
        content_container.setObjectName("fxTransparent")
        content_container.setMinimumWidth(432)
        content_container.setMaximumWidth(640)
        content_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        shell.addWidget(content_container, stretch=10)
        shell.addStretch(1)

        outer = QVBoxLayout(content_container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)

        # Approved Concept 01 (Ascent) horizontal lockup with text fallback if missing
        lockup_path = find_optional_asset(
            "branding", "kairivum-lockup-horizontal-white-transparent.svg"
        )
        self.brand_svg_widget: QSvgWidget | None = None
        self.wordmark_label: QLabel | None = None
        if lockup_path is not None:
            brand_widget = _ClickableBrandSvg(
                str(lockup_path), self._controller.reset, content_container
            )
            brand_widget.setObjectName("brandLockup")
            brand_widget.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            brand_widget.setFixedSize(210, 72)
            brand_widget.setAccessibleName("Kairivum — click to reset timer")
            self.brand_svg_widget = brand_widget
            outer.addWidget(brand_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        else:
            wordmark = _ClickableWordmark(
                "KAIRIVUM", self._controller.reset, content_container
            )
            wordmark.setObjectName("wordmarkLabel")
            wordmark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wordmark.setAccessibleName("Kairivum — click to reset timer")
            self.wordmark_label = wordmark
            outer.addWidget(wordmark)

        self.tabs = QTabWidget(content_container)
        self.tabs.setObjectName("mainTabs")
        self.tabs.setAccessibleName("Kairivum sections")
        outer.addWidget(self.tabs, stretch=1)

        # --- Timer tab ---
        timer_tab = QWidget(self.tabs)
        timer_tab.setObjectName("fxTransparent")
        root = QVBoxLayout(timer_tab)
        root.setContentsMargins(0, 18, 0, 0)
        root.setSpacing(12)

        self.countdown_label = QLabel("00:00", timer_tab)
        self.countdown_label.setObjectName("countdownLabel")
        self.countdown_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.countdown_label.setAccessibleName("Remaining countdown time")
        root.addWidget(self.countdown_label)

        duration_label = QLabel("Duration (MM:SS, HH:MM:SS, or minutes)", timer_tab)
        duration_label.setObjectName("fieldLabel")
        root.addWidget(duration_label)

        self.duration_input = QLineEdit(timer_tab)
        self.duration_input.setObjectName("durationInput")
        self.duration_input.setPlaceholderText("e.g. 25:00, 1:30:00, or 25")
        self.duration_input.setText("25:00")
        self.duration_input.setAccessibleName("Countdown duration")
        self.duration_input.returnPressed.connect(self._on_duration_committed)
        root.addWidget(self.duration_input)

        task_label = QLabel("Task name (optional)", timer_tab)
        task_label.setObjectName("fieldLabel")
        root.addWidget(task_label)

        self.task_input = QLineEdit(timer_tab)
        self.task_input.setObjectName("taskInput")
        self.task_input.setPlaceholderText("Optional session label")
        self.task_input.setAccessibleName("Optional task name")
        self.task_input.returnPressed.connect(lambda: self.primary_button.setFocus())
        root.addWidget(self.task_input)

        # Primary Start/Stop toggle + compact fast-forward button while active
        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)
        controls_row.addStretch(1)

        self.primary_button = QPushButton("Start", timer_tab)
        self.primary_button.setObjectName("primaryControlButton")
        self.primary_button.setAccessibleName("Start countdown")
        self.primary_button.clicked.connect(self._on_primary_clicked)
        controls_row.addWidget(self.primary_button)

        self.finish_button = QPushButton("▸▸", timer_tab)
        self.finish_button.setObjectName("iconControlButton")
        self.finish_button.setToolTip("Skip to end and complete session")
        self.finish_button.setAccessibleName("Skip to end of countdown")
        self.finish_button.clicked.connect(self._controller.finish_now)
        controls_row.addWidget(self.finish_button)

        controls_row.addStretch(1)
        root.addLayout(controls_row)

        self.widget_toggle_button: QPushButton | None = None
        self.quit_button: QPushButton | None = None
        if on_toggle_widget is not None or on_quit is not None:
            utility_row = QHBoxLayout()
            utility_row.setSpacing(8)
            if on_toggle_widget is not None:
                self.widget_toggle_button = QPushButton("Show Floating Widget", timer_tab)
                self.widget_toggle_button.setAccessibleName("Toggle floating timer widget")
                self.widget_toggle_button.clicked.connect(on_toggle_widget)
                utility_row.addWidget(self.widget_toggle_button)
            if on_quit is not None:
                self.quit_button = QPushButton("Quit", timer_tab)
                self.quit_button.setAccessibleName("Quit Kairivum")
                self.quit_button.clicked.connect(on_quit)
                utility_row.addWidget(self.quit_button)
            root.addLayout(utility_row)

        self.status_label = QLabel("", timer_tab)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("Timer status")
        root.addWidget(self.status_label)

        root.addStretch(1)

        # Deterministic keyboard tab order across Timer controls
        QWidget.setTabOrder(self.duration_input, self.task_input)
        QWidget.setTabOrder(self.task_input, self.primary_button)
        if self.widget_toggle_button is not None:
            QWidget.setTabOrder(self.primary_button, self.widget_toggle_button)
            if self.quit_button is not None:
                QWidget.setTabOrder(self.widget_toggle_button, self.quit_button)
        elif self.quit_button is not None:
            QWidget.setTabOrder(self.primary_button, self.quit_button)

        self.tabs.addTab(timer_tab, "Timer")
        self.tabs.currentChanged.connect(
            lambda index: self.background_fx.set_active(index == 0)
        )

        # --- History & Statistics tabs ---
        self.history_view: HistoryView | None = None
        self.statistics_view: StatisticsView | None = None

        if repository is not None:
            self.history_view = HistoryView(
                repository=repository,
                on_data_changed=self._on_history_mutated,
                confirm_clear=confirm_clear_history,
                parent=self.tabs,
            )
            self.tabs.addTab(self.history_view, "History")

        if statistics is not None:
            self.statistics_view = StatisticsView(statistics=statistics, parent=self.tabs)
            self.tabs.addTab(self.statistics_view, "Statistics")

        self._controller.subscribe(self.apply_snapshot)
        self.apply_snapshot(self._controller.snapshot)
        self._update_responsive_scale()

    def _update_responsive_scale(self) -> None:
        """Scale countdown typography and brand header smoothly with window size."""
        scale = min(self.width() / 560.0, self.height() / 540.0)
        clamped = max(1.0, min(1.75, scale))

        available_width = max(360, self.width() - 48)
        max_px_for_width = int(available_width / 8.2)
        countdown_px = max(48, min(int(round(64 * clamped)), max_px_for_width))
        self.countdown_label.setStyleSheet(
            f'font-family: "Consolas", "Segoe UI", monospace; '
            f"font-size: {countdown_px}px; font-weight: 600; color: #FFFFFF; padding: 16px 8px;"
        )

        if self.brand_svg_widget is not None:
            logo_scale = max(1.0, min(1.35, scale))
            self.brand_svg_widget.setFixedSize(
                int(round(210 * logo_scale)),
                int(round(72 * logo_scale)),
            )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_responsive_scale()

    def _on_duration_committed(self) -> None:
        """Validate and preview typed duration on Enter without starting the timer."""
        if self._controller.snapshot.state in (TimerState.RUNNING, TimerState.PAUSED):
            return
        try:
            seconds = parse_duration_text(self.duration_input.text())
        except ValueError as exc:
            self.status_label.setText(str(exc))
            self.status_label.setProperty("error", True)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)
            return

        self.countdown_label.setText(format_remaining(seconds))
        self.status_label.setText("Ready.")
        self.status_label.setProperty("error", False)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        self.primary_button.setFocus()

    def _on_start_clicked(self) -> None:
        if self._controller.snapshot.state in (TimerState.RUNNING, TimerState.PAUSED):
            return
        self._controller.start_from_text(
            self.duration_input.text(),
            task_name=self.task_input.text(),
        )

    def _play_button_sound(self, *, is_start: bool) -> None:
        if self._on_button_sound is not None:
            try:
                self._on_button_sound(is_start=is_start)
            except Exception:
                pass

    def _on_primary_clicked(self) -> None:
        state = self._controller.snapshot.state
        if state is TimerState.RUNNING:
            self._controller.pause()
            self._play_button_sound(is_start=False)
        elif state is TimerState.PAUSED:
            self._controller.resume()
            self._play_button_sound(is_start=True)
        else:
            if self._controller.start_from_text(
                self.duration_input.text(),
                task_name=self.task_input.text(),
            ):
                self._play_button_sound(is_start=True)

    def _on_history_mutated(self) -> None:
        if self.statistics_view is not None:
            self.statistics_view.refresh()

    def refresh_data(self) -> None:
        """Refresh History and Statistics views from the local SQLite store."""
        if self.history_view is not None:
            self.history_view.refresh()
        if self.statistics_view is not None:
            self.statistics_view.refresh()

    def apply_snapshot(self, snapshot: TimerSnapshot) -> None:
        """Render the latest controller snapshot without embedding timer logic."""
        self.countdown_label.setText(snapshot.formatted_remaining)
        self.status_label.setText(snapshot.status_message)
        self.status_label.setProperty("error", snapshot.is_error)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

        is_running = snapshot.state is TimerState.RUNNING
        is_paused = snapshot.state is TimerState.PAUSED
        is_active = is_running or is_paused
        self.background_fx.set_running(is_running)

        self.duration_input.setEnabled(not is_active)
        self.task_input.setEnabled(not is_active)

        if is_running:
            self.primary_button.setText("Stop")
            self.primary_button.setAccessibleName("Stop countdown without resetting")
        else:
            self.primary_button.setText("Start")
            self.primary_button.setAccessibleName(
                "Resume countdown" if is_paused else "Start countdown"
            )

        self.primary_button.setProperty("running", is_running)
        self.primary_button.style().unpolish(self.primary_button)
        self.primary_button.style().polish(self.primary_button)

        self.finish_button.setVisible(is_active)
        self.finish_button.setEnabled(is_active)

    def set_hide_to_tray_on_close(self, enabled: bool) -> None:
        self._hide_to_tray_on_close = enabled

    def allow_close(self) -> None:
        self._allow_close = True

    def set_widget_visible(self, visible: bool) -> None:
        if self.widget_toggle_button is not None:
            self.widget_toggle_button.setText(
                "Hide Floating Widget" if visible else "Show Floating Widget"
            )

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._hide_to_tray_on_close and not self._allow_close:
            event.ignore()
            self.hide()
            return
        self._controller.unsubscribe(self.apply_snapshot)
        super().closeEvent(event)
