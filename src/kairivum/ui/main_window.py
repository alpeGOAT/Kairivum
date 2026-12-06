"""Main window observing the shared ``ApplicationController`` and local history/statistics."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from kairivum.application.controller import ApplicationController
from kairivum.application.statistics import StatisticsService
from kairivum.domain.models import TimerSnapshot, TimerState
from kairivum.infrastructure.resources import find_optional_asset
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.ui.history_view import HistoryView
from kairivum.ui.statistics_view import StatisticsView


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
        hide_to_tray_on_close: bool = False,
        confirm_clear_history: Callable[[int], bool] | None = None,
    ) -> None:
        super().__init__()
        self._controller = controller
        self._hide_to_tray_on_close = hide_to_tray_on_close
        self._allow_close = False

        self.setWindowTitle("Kairivum")
        self.setMinimumSize(480, 440)

        icon_path = find_optional_asset("branding", "kairivum.ico")
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))

        central = QWidget(self)
        self.setCentralWidget(central)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(12)

        # Approved Concept 01 (Ascent) horizontal lockup with text fallback if missing
        lockup_path = find_optional_asset(
            "branding", "kairivum-lockup-horizontal-white-transparent.svg"
        )
        self.brand_svg_widget: QSvgWidget | None = None
        self.wordmark_label: QLabel | None = None
        if lockup_path is not None:
            brand_widget = QSvgWidget(str(lockup_path), central)
            brand_widget.setObjectName("brandLockup")
            brand_widget.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            brand_widget.setFixedSize(210, 72)
            brand_widget.setAccessibleName("Kairivum")
            self.brand_svg_widget = brand_widget
            outer.addWidget(brand_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        else:
            wordmark = QLabel("KAIRIVUM", central)
            wordmark.setObjectName("wordmarkLabel")
            wordmark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.wordmark_label = wordmark
            outer.addWidget(wordmark)

        self.tabs = QTabWidget(central)
        self.tabs.setAccessibleName("Kairivum sections")
        outer.addWidget(self.tabs, stretch=1)

        # --- Timer tab ---
        timer_tab = QWidget(self.tabs)
        root = QVBoxLayout(timer_tab)
        root.setContentsMargins(4, 12, 4, 4)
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
        self.duration_input.returnPressed.connect(self._on_start_clicked)
        root.addWidget(self.duration_input)

        task_label = QLabel("Task name (optional)", timer_tab)
        task_label.setObjectName("fieldLabel")
        root.addWidget(task_label)

        self.task_input = QLineEdit(timer_tab)
        self.task_input.setObjectName("taskInput")
        self.task_input.setPlaceholderText("Optional session label")
        self.task_input.setAccessibleName("Optional task name")
        self.task_input.returnPressed.connect(self._on_start_clicked)
        root.addWidget(self.task_input)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)

        self.start_button = QPushButton("Start", timer_tab)
        self.start_button.setAccessibleName("Start countdown")
        self.start_button.clicked.connect(self._on_start_clicked)
        controls_row.addWidget(self.start_button)

        self.pause_button = QPushButton("Pause", timer_tab)
        self.pause_button.setAccessibleName("Pause countdown")
        self.pause_button.clicked.connect(self._controller.pause)
        controls_row.addWidget(self.pause_button)

        self.resume_button = QPushButton("Resume", timer_tab)
        self.resume_button.setAccessibleName("Resume countdown")
        self.resume_button.clicked.connect(self._controller.resume)
        controls_row.addWidget(self.resume_button)

        self.reset_button = QPushButton("Reset", timer_tab)
        self.reset_button.setAccessibleName("Reset countdown")
        self.reset_button.clicked.connect(self._controller.reset)
        controls_row.addWidget(self.reset_button)

        self.stop_button = QPushButton("Stop", timer_tab)
        self.stop_button.setAccessibleName("Stop countdown")
        self.stop_button.clicked.connect(self._controller.stop)
        controls_row.addWidget(self.stop_button)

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
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("Timer status")
        root.addWidget(self.status_label)

        root.addStretch(1)

        # Deterministic keyboard tab order across Timer controls
        QWidget.setTabOrder(self.duration_input, self.task_input)
        QWidget.setTabOrder(self.task_input, self.start_button)
        QWidget.setTabOrder(self.start_button, self.pause_button)
        QWidget.setTabOrder(self.pause_button, self.resume_button)
        QWidget.setTabOrder(self.resume_button, self.reset_button)
        QWidget.setTabOrder(self.reset_button, self.stop_button)
        if self.widget_toggle_button is not None:
            QWidget.setTabOrder(self.stop_button, self.widget_toggle_button)
            if self.quit_button is not None:
                QWidget.setTabOrder(self.widget_toggle_button, self.quit_button)
        elif self.quit_button is not None:
            QWidget.setTabOrder(self.stop_button, self.quit_button)

        self.tabs.addTab(timer_tab, "Timer")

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

    def _on_start_clicked(self) -> None:
        self._controller.start_from_text(
            self.duration_input.text(),
            task_name=self.task_input.text(),
        )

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

        self.duration_input.setEnabled(not is_active)
        self.task_input.setEnabled(not is_active)

        self.start_button.setEnabled(not is_active)
        self.pause_button.setEnabled(is_running)
        self.resume_button.setEnabled(is_paused)
        self.reset_button.setEnabled(snapshot.state is not TimerState.IDLE)
        self.stop_button.setEnabled(is_active)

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
