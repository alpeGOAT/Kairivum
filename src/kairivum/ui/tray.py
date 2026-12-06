"""Windows system tray integration with dark/light taskbar icon auto-detection."""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerSnapshot, TimerState
from kairivum.infrastructure.resources import find_optional_asset


def detect_windows_light_taskbar() -> bool:
    """Return True if Windows reports a light taskbar (SystemUsesLightTheme == 1).

    Falls back to False (dark taskbar -> white icon) if unavailable.
    """
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _reg_type = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(value == 1)
    except OSError:
        return False


def build_tray_icon(use_light_taskbar: bool | None = None) -> QIcon:
    """Load the approved monochrome tray icon pair matching the Windows taskbar theme.

    Falls back to a high-contrast monochrome programmatic icon if files are missing.
    """
    is_light = (
        detect_windows_light_taskbar() if use_light_taskbar is None else use_light_taskbar
    )
    variant = "black" if is_light else "white"

    icon = QIcon()
    for size in (16, 32):
        path = find_optional_asset("branding", f"kairivum-tray-{size}-{variant}.png")
        if path is not None:
            icon.addFile(str(path))

    if not icon.isNull():
        return icon

    # Neutral monochrome fallback if tray assets are unavailable
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setPen(QColor("#000000" if is_light else "#FFFFFF"))
    painter.setBrush(QColor("#000000" if is_light else "#FFFFFF"))
    painter.drawRect(3, 3, 10, 10)
    painter.end()
    return QIcon(pixmap)


class SystemTrayManager:
    """Manages the Windows system tray icon, menu actions, and desktop notifications."""

    def __init__(
        self,
        controller: ApplicationController,
        on_show_main: Callable[[], None],
        on_toggle_widget: Callable[[], None],
        on_quit: Callable[[], None],
        *,
        tray_available_override: bool | None = None,
        light_taskbar_override: bool | None = None,
    ) -> None:
        self._controller = controller
        self._on_show_main = on_show_main
        self._on_toggle_widget = on_toggle_widget
        self._on_quit = on_quit
        self._available = (
            QSystemTrayIcon.isSystemTrayAvailable()
            if tray_available_override is None
            else tray_available_override
        )
        self._tray: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None

        self.show_main_action: QAction | None = None
        self.toggle_widget_action: QAction | None = None
        self.pause_action: QAction | None = None
        self.resume_action: QAction | None = None
        self.reset_action: QAction | None = None
        self.stop_action: QAction | None = None
        self.quit_action: QAction | None = None

        if self._available:
            self._setup_tray(light_taskbar_override=light_taskbar_override)

        self._controller.subscribe(self.apply_snapshot)
        self.apply_snapshot(self._controller.snapshot)

    @property
    def is_available(self) -> bool:
        return self._available

    @property
    def tray_icon(self) -> QSystemTrayIcon | None:
        return self._tray

    def _setup_tray(self, *, light_taskbar_override: bool | None) -> None:
        tray = QSystemTrayIcon(build_tray_icon(light_taskbar_override))
        menu = QMenu()

        self.show_main_action = menu.addAction("Show Main Window")
        self.show_main_action.triggered.connect(self._on_show_main)

        self.toggle_widget_action = menu.addAction("Show Floating Widget")
        self.toggle_widget_action.triggered.connect(self._on_toggle_widget)

        menu.addSeparator()

        self.pause_action = menu.addAction("Pause")
        self.pause_action.triggered.connect(self._controller.pause)

        self.resume_action = menu.addAction("Resume")
        self.resume_action.triggered.connect(self._controller.resume)

        self.reset_action = menu.addAction("Reset")
        self.reset_action.triggered.connect(self._controller.reset)

        self.stop_action = menu.addAction("Stop")
        self.stop_action.triggered.connect(self._controller.stop)

        menu.addSeparator()

        self.quit_action = menu.addAction("Quit")
        self.quit_action.triggered.connect(self._on_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_activated)

        self._menu = menu
        self._tray = tray

    def show(self) -> None:
        if self._tray is not None:
            self._tray.show()

    def hide(self) -> None:
        if self._tray is not None:
            self._tray.hide()

    def set_widget_visible(self, visible: bool) -> None:
        if self.toggle_widget_action is not None:
            self.toggle_widget_action.setText(
                "Hide Floating Widget" if visible else "Show Floating Widget"
            )

    def apply_snapshot(self, snapshot: TimerSnapshot) -> None:
        if self._tray is None:
            return

        state_label = snapshot.state.value.capitalize()
        self._tray.setToolTip(f"Kairivum — {snapshot.formatted_remaining} ({state_label})")

        is_running = snapshot.state is TimerState.RUNNING
        is_paused = snapshot.state is TimerState.PAUSED
        is_active = is_running or is_paused

        if self.pause_action is not None:
            self.pause_action.setEnabled(is_running)
        if self.resume_action is not None:
            self.resume_action.setEnabled(is_paused)
        if self.reset_action is not None:
            self.reset_action.setEnabled(snapshot.state is not TimerState.IDLE)
        if self.stop_action is not None:
            self.stop_action.setEnabled(is_active)

    def notify_completion(self, title: str, message: str) -> bool:
        """DesktopNotifier implementation using QSystemTrayIcon.showMessage."""
        if self._tray is None or not self._available:
            return False
        try:
            self._tray.showMessage(title, message, self._tray.icon(), 5000)
            return True
        except Exception:
            return False

    def cleanup(self) -> None:
        self._controller.unsubscribe(self.apply_snapshot)
        if self._tray is not None:
            self._tray.hide()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_show_main()
