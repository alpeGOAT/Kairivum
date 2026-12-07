"""Main window observing the shared ``ApplicationController`` and local history/statistics."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QMouseEvent, QPainter, QPixmap, QResizeEvent, QShowEvent
from PySide6.QtSvg import QSvgRenderer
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
from kairivum.infrastructure.settings import DEFAULT_DURATION_TEXT, SettingsService
from kairivum.ui.background_fx import InteractiveBackground
from kairivum.ui.history_view import HistoryView
from kairivum.ui.statistics_view import StatisticsView
from kairivum.ui.window_chrome import apply_dark_title_bar


_ICON_PIP = (
    '<rect x="3" y="4" width="18" height="15" rx="2.5"/>'
    '<rect x="11.5" y="11" width="7.5" height="5.5" rx="1.2" fill="currentColor" stroke="none"/>'
)
_ICON_POWER = '<path d="M12 3.5v8"/><path d="M6.7 6.7a7.5 7.5 0 1 0 10.6 0"/>'


def _pip_icon(color: str, size: int = 18) -> QIcon:
    """Picture-in-picture icon for the floating-widget toggle."""
    return _header_icon(_ICON_PIP, color, size)


def _header_icon(body: str, color: str, size: int = 18) -> QIcon:
    """Render a crisp 1x/2x HiDPI monochrome 24x24 stroke icon."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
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
        settings: SettingsService | None = None,
        on_toggle_widget: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        on_button_sound: Callable[..., object] | None = None,
        hide_to_tray_on_close: bool = False,
        confirm_clear_history: Callable[[int], bool] | None = None,
    ) -> None:
        super().__init__()
        self._controller = controller
        self._settings = settings
        self._on_button_sound = on_button_sound
        self._hide_to_tray_on_close = hide_to_tray_on_close
        self._allow_close = False

        self.setWindowTitle("Kairivum")
        self.setMinimumSize(480, 500)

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

        # Approved Concept 01 (Ascent) horizontal lockup centered in header,
        # flanked by a quiet Quit (power) icon on the left and the PiP toggle on
        # the right. A missing icon is replaced by a 36 px spacer so the lockup
        # stays centered.
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(0)

        self.quit_button: QPushButton | None = None
        if on_quit is not None:
            self.quit_button = QPushButton(content_container)
            self.quit_button.setObjectName("headerIconButton")
            self.quit_button.setIcon(_header_icon(_ICON_POWER, "#777777", 18))
            self.quit_button.setIconSize(QSize(18, 18))
            self.quit_button.setFixedSize(36, 36)
            self.quit_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.quit_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.quit_button.setToolTip("Quit Kairivum")
            self.quit_button.setAccessibleName("Quit Kairivum")
            self.quit_button.clicked.connect(on_quit)
            header_row.addWidget(
                self.quit_button,
                alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        elif on_toggle_widget is not None:
            header_row.addSpacing(36)
        header_row.addStretch(1)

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
            header_row.addWidget(brand_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        else:
            wordmark = _ClickableWordmark(
                "KAIRIVUM", self._controller.reset, content_container
            )
            wordmark.setObjectName("wordmarkLabel")
            wordmark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wordmark.setAccessibleName("Kairivum — click to reset timer")
            self.wordmark_label = wordmark
            header_row.addWidget(wordmark, alignment=Qt.AlignmentFlag.AlignCenter)

        header_row.addStretch(1)

        self._icon_pip_idle = _pip_icon("#777777", 18)
        self._icon_pip_active = _pip_icon("#FFFFFF", 18)
        self.widget_toggle_button: QPushButton | None = None
        if on_toggle_widget is not None:
            self.widget_toggle_button = QPushButton(content_container)
            self.widget_toggle_button.setObjectName("headerIconButton")
            self.widget_toggle_button.setIcon(self._icon_pip_idle)
            self.widget_toggle_button.setIconSize(QSize(18, 18))
            self.widget_toggle_button.setFixedSize(36, 36)
            self.widget_toggle_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.widget_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.widget_toggle_button.setToolTip("Show Floating Widget")
            self.widget_toggle_button.setAccessibleName("Toggle floating timer widget")
            self.widget_toggle_button.clicked.connect(on_toggle_widget)
            header_row.addWidget(
                self.widget_toggle_button,
                alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )
        elif self.quit_button is not None:
            header_row.addSpacing(36)

        outer.addLayout(header_row)

        self.tabs = QTabWidget(content_container)
        self.tabs.setObjectName("mainTabs")
        self.tabs.setAccessibleName("Kairivum sections")
        outer.addWidget(self.tabs, stretch=1)

        # --- Timer tab ---
        timer_tab = QWidget(self.tabs)
        timer_tab.setObjectName("fxTransparent")
        root = QVBoxLayout(timer_tab)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(12)
        root.addStretch(1)

        self.countdown_label = QLabel("00:00", timer_tab)
        self.countdown_label.setObjectName("countdownLabel")
        self.countdown_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.countdown_label.setAccessibleName("Remaining countdown time")
        root.addWidget(self.countdown_label)

        inputs_group = QWidget(timer_tab)
        inputs_group.setObjectName("fxTransparent")
        inputs_group.setFixedWidth(360)

        inputs_row = QHBoxLayout(inputs_group)
        inputs_row.setContentsMargins(0, 0, 0, 0)
        inputs_row.setSpacing(10)

        duration_col = QVBoxLayout()
        duration_col.setContentsMargins(0, 0, 0, 0)
        duration_col.setSpacing(4)

        duration_label = QLabel("Duration", inputs_group)
        duration_label.setObjectName("fieldLabel")
        duration_col.addWidget(duration_label)

        initial_duration = (
            self._settings.load_last_duration()
            if self._settings is not None
            else DEFAULT_DURATION_TEXT
        )
        self.duration_input = QLineEdit(inputs_group)
        self.duration_input.setObjectName("durationInput")
        self.duration_input.setPlaceholderText("25:00")
        self.duration_input.setToolTip("MM:SS, HH:MM:SS, or minutes (e.g. 25:00, 1:30:00, 25)")
        self.duration_input.setText(initial_duration)
        self.duration_input.setFixedWidth(120)
        self.duration_input.setAccessibleName("Countdown duration")
        self.duration_input.returnPressed.connect(self._on_duration_committed)
        duration_col.addWidget(self.duration_input)
        inputs_row.addLayout(duration_col)

        task_col = QVBoxLayout()
        task_col.setContentsMargins(0, 0, 0, 0)
        task_col.setSpacing(4)

        task_label = QLabel("Task", inputs_group)
        task_label.setObjectName("fieldLabel")
        task_col.addWidget(task_label)

        self.task_input = QLineEdit(inputs_group)
        self.task_input.setObjectName("taskInput")
        self.task_input.setPlaceholderText("Optional")
        self.task_input.setAccessibleName("Optional task name")
        self.task_input.returnPressed.connect(lambda: self.primary_button.setFocus())
        task_col.addWidget(self.task_input)
        inputs_row.addLayout(task_col, stretch=1)

        root.addWidget(inputs_group, alignment=Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(4)

        # Primary Start/Stop toggle + compact fast-forward button while active.
        # Mirror finish_button's footprint (46 px + 8 px gap) on the left so
        # Start/Stop stays dead-center and never shifts horizontally.
        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)
        controls_row.addStretch(1)
        controls_row.addSpacing(54)

        self.primary_button = QPushButton("Start", timer_tab)
        self.primary_button.setObjectName("primaryControlButton")
        self.primary_button.setAccessibleName("Start countdown")
        self.primary_button.clicked.connect(self._on_primary_clicked)
        controls_row.addWidget(self.primary_button)

        self.finish_button = QPushButton("▸▸", timer_tab)
        self.finish_button.setObjectName("iconControlButton")
        self.finish_button.setToolTip("Skip to end and complete session")
        self.finish_button.setAccessibleName("Skip to end of countdown")
        finish_policy = self.finish_button.sizePolicy()
        finish_policy.setRetainSizeWhenHidden(True)
        self.finish_button.setSizePolicy(finish_policy)
        self.finish_button.clicked.connect(self._controller.finish_now)
        controls_row.addWidget(self.finish_button)

        controls_row.addStretch(1)
        root.addLayout(controls_row)

        self.status_label = QLabel("", timer_tab)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("Timer status")
        root.addWidget(self.status_label)

        root.addStretch(2)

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

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        apply_dark_title_bar(self)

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
        text = self.duration_input.text()
        if self._controller.start_from_text(
            text,
            task_name=self.task_input.text(),
        ):
            if self._settings is not None:
                self._settings.save_last_duration(text)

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
            self.start_from_inputs()

    def start_from_inputs(self) -> bool:
        """Start a new countdown from the Duration/Task fields; also used by the
        floating widget's play button. Returns ``True`` if the timer started."""
        if self._controller.snapshot.state in (TimerState.RUNNING, TimerState.PAUSED):
            return False
        text = self.duration_input.text()
        if not self._controller.start_from_text(text, task_name=self.task_input.text()):
            return False
        if self._settings is not None:
            self._settings.save_last_duration(text)
        self._play_button_sound(is_start=True)
        return True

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
            self.widget_toggle_button.setIcon(
                self._icon_pip_active if visible else self._icon_pip_idle
            )
            self.widget_toggle_button.setToolTip(
                "Hide Floating Widget" if visible else "Show Floating Widget"
            )
            self.widget_toggle_button.setProperty("active", visible)
            self.widget_toggle_button.style().unpolish(self.widget_toggle_button)
            self.widget_toggle_button.style().polish(self.widget_toggle_button)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._hide_to_tray_on_close and not self._allow_close:
            event.ignore()
            self.hide()
            return
        self._controller.unsubscribe(self.apply_snapshot)
        super().closeEvent(event)
