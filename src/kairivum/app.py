"""Application bootstrap wiring controller, SQLite history, windows, tray, and alerts."""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication

from kairivum.application.controller import ApplicationController
from kairivum.application.statistics import StatisticsService
from kairivum.domain.clock import Clock, SystemClock
from kairivum.domain.models import SessionOutcome, TerminalEvent
from kairivum.infrastructure.audio import AudioPlayer, QtAudioPlayer
from kairivum.infrastructure.database import StorageError
from kairivum.infrastructure.notifications import DesktopNotifier, NotificationService
from kairivum.infrastructure.power import AutoPauseOnSuspendPolicy, WindowsPowerEventFilter
from kairivum.infrastructure.resources import load_stylesheet
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.infrastructure.settings import SettingsService
from kairivum.infrastructure.single_instance import SingleInstanceGuard
from kairivum.ui.floating_widget import FloatingWidget
from kairivum.ui.main_window import MainWindow
from kairivum.ui.tray import SystemTrayManager

UI_REFRESH_INTERVAL_MS = 100


@dataclass
class KairivumRuntime:
    """Live application composition sharing one controller across all views."""

    app: QApplication
    controller: ApplicationController
    repository: SessionRepository
    statistics: StatisticsService
    settings: SettingsService
    main_window: MainWindow
    floating_widget: FloatingWidget
    tray: SystemTrayManager
    notifications: NotificationService
    audio_player: AudioPlayer
    power_policy: AutoPauseOnSuspendPolicy
    power_filter: WindowsPowerEventFilter
    refresh_timer: QTimer
    single_instance: SingleInstanceGuard | None = None

    def show_main_window(self) -> None:
        self.main_window.setWindowState(
            self.main_window.windowState() & ~Qt.WindowState.WindowMinimized
        )
        self.main_window.show()
        self.main_window.raise_()
        self.main_window.activateWindow()

    def toggle_floating_widget(self) -> None:
        if self.floating_widget.isVisible():
            self.floating_widget.hide()
        else:
            self.floating_widget.restore_position()
            self.floating_widget.show()
            self.floating_widget.raise_()

    def sync_widget_visibility(self, visible: bool) -> None:
        self.main_window.set_widget_visible(visible)
        self.tray.set_widget_visible(visible)

    def quit_application(self) -> None:
        self.refresh_timer.stop()
        self.app.removeNativeEventFilter(self.power_filter)
        self.floating_widget.save_current_position()
        self.floating_widget.close()
        self.tray.cleanup()
        self.main_window.allow_close()
        self.main_window.close()
        if self.single_instance is not None:
            self.single_instance.close()
        try:
            self.repository.close()
        except Exception:
            pass
        self.app.quit()


def create_runtime(
    argv: Sequence[str] | None = None,
    *,
    clock: Clock | None = None,
    repository: SessionRepository | None = None,
    settings: SettingsService | None = None,
    audio_player: AudioPlayer | None = None,
    notifier: DesktopNotifier | None = None,
    tray_available_override: bool | None = None,
    confirm_clear_history: Callable[[int], bool] | None = None,
    single_instance: SingleInstanceGuard | None = None,
) -> KairivumRuntime:
    """Build the full Kairivum desktop runtime with injectable dependencies."""
    qt_args = list(argv) if argv is not None else sys.argv
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(qt_args)

    app.setApplicationName("Kairivum")
    stylesheet = load_stylesheet()
    if stylesheet:
        app.setStyleSheet(stylesheet)

    resolved_clock = clock if clock is not None else SystemClock()
    resolved_repository = repository if repository is not None else SessionRepository()
    resolved_statistics = StatisticsService(resolved_repository)
    resolved_settings = settings if settings is not None else SettingsService()
    resolved_audio = audio_player if audio_player is not None else QtAudioPlayer()

    controller = ApplicationController(clock=resolved_clock)

    runtime_ref: list[KairivumRuntime] = []

    def _show_main() -> None:
        if runtime_ref:
            runtime_ref[0].show_main_window()

    def _toggle_widget() -> None:
        if runtime_ref:
            runtime_ref[0].toggle_floating_widget()

    def _quit() -> None:
        if runtime_ref:
            runtime_ref[0].quit_application()

    def _on_widget_visibility(visible: bool) -> None:
        if runtime_ref:
            runtime_ref[0].sync_widget_visibility(visible)

    tray = SystemTrayManager(
        controller=controller,
        on_show_main=_show_main,
        on_toggle_widget=_toggle_widget,
        on_quit=_quit,
        tray_available_override=tray_available_override,
    )

    main_window = MainWindow(
        controller=controller,
        repository=resolved_repository,
        statistics=resolved_statistics,
        settings=resolved_settings,
        on_toggle_widget=_toggle_widget,
        on_quit=_quit,
        on_button_sound=resolved_audio.play_button_click,
        hide_to_tray_on_close=tray.is_available,
        confirm_clear_history=confirm_clear_history,
    )

    floating_widget = FloatingWidget(
        controller=controller,
        settings=resolved_settings,
        on_return_to_main=_show_main,
        on_visibility_changed=_on_widget_visibility,
        on_button_sound=resolved_audio.play_button_click,
        on_start=main_window.start_from_inputs,
    )

    def _persist_terminal_event(event: TerminalEvent) -> None:
        # Confirmed owner rule: only naturally completed sessions are saved to history.
        if event.outcome is not SessionOutcome.COMPLETED:
            return
        try:
            resolved_repository.save_terminal_event(event)
            main_window.refresh_data()
        except StorageError as exc:
            controller.report_storage_error(
                f"Session finished, but could not be saved locally: {exc}"
            )

    controller.subscribe_terminal_events(_persist_terminal_event)

    resolved_notifier = notifier if notifier is not None else tray
    notifications = NotificationService(
        notifier=resolved_notifier,
        audio_player=resolved_audio,
    )
    controller.subscribe_terminal_events(notifications.handle_terminal_event)

    app.setQuitOnLastWindowClosed(not tray.is_available)

    power_policy = AutoPauseOnSuspendPolicy(controller)
    power_filter = WindowsPowerEventFilter(power_policy.on_system_suspend)
    app.installNativeEventFilter(power_filter)

    refresh_timer = QTimer(app)
    refresh_timer.setInterval(UI_REFRESH_INTERVAL_MS)
    refresh_timer.timeout.connect(controller.tick)
    refresh_timer.start()

    runtime = KairivumRuntime(
        app=app,
        controller=controller,
        repository=resolved_repository,
        statistics=resolved_statistics,
        settings=resolved_settings,
        main_window=main_window,
        floating_widget=floating_widget,
        tray=tray,
        notifications=notifications,
        audio_player=resolved_audio,
        power_policy=power_policy,
        power_filter=power_filter,
        refresh_timer=refresh_timer,
        single_instance=single_instance,
    )
    runtime_ref.append(runtime)
    if single_instance is not None:
        single_instance.set_activate_callback(runtime.show_main_window)
    app.setProperty("_kairivum_runtime", runtime)
    return runtime


def create_application(
    argv: Sequence[str] | None = None,
) -> tuple[QApplication, ApplicationController, MainWindow]:
    """Convenience wrapper returning ``(app, controller, main_window)``."""
    runtime = create_runtime(argv)
    return runtime.app, runtime.controller, runtime.main_window


def _run_smoke_test() -> int:
    """Verify bundled resources, SQLite persistence, tray, widget, and audio offline."""
    from kairivum.infrastructure.resources import find_optional_asset, load_stylesheet

    with tempfile.TemporaryDirectory(prefix="kairivum-smoke-") as tmp_dir:
        tmp = Path(tmp_dir)
        repo = SessionRepository(tmp / "smoke.db")
        settings = SettingsService(QSettings(str(tmp / "smoke.ini"), QSettings.Format.IniFormat))
        runtime = create_runtime([], repository=repo, settings=settings)

        assert load_stylesheet(), "Bundled styles.qss missing or empty"
        assert find_optional_asset("branding", "kairivum.ico") is not None
        assert (
            find_optional_asset("branding", "kairivum-lockup-horizontal-white-transparent.svg")
            is not None
        )
        assert find_optional_asset("sounds", "chime.wav") is not None
        assert runtime.main_window.brand_svg_widget is not None
        assert not runtime.main_window.windowIcon().isNull()
        assert runtime.audio_player.sound_path is not None

        # Verify SQLite persistence round-trip for a naturally completed session
        from datetime import datetime, timezone

        now_utc = datetime.now(timezone.utc)
        repo.save_terminal_event(
            TerminalEvent(
                session_id="smoke-session",
                outcome=SessionOutcome.COMPLETED,
                configured_duration_seconds=60,
                active_elapsed_ns=60_000_000_000,
                remaining_ns=0,
                task_name="Smoke",
                started_at_utc=now_utc,
                ended_at_utc=now_utc,
            )
        )
        assert len(repo.list_sessions()) == 1

        if runtime.tray.is_available:
            runtime.tray.show()
        runtime.main_window.show()
        runtime.toggle_floating_widget()
        QTimer.singleShot(300, runtime.quit_application)
        return runtime.app.exec()


def main(argv: Sequence[str] | None = None) -> int:
    """Launch Kairivum on Windows."""
    args = list(argv) if argv is not None else sys.argv[1:]
    if "--smoke-test" in args:
        return _run_smoke_test()

    qt_args = [sys.argv[0], *args] if sys.argv else args
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication(qt_args)

    guard = SingleInstanceGuard()
    if not guard.try_acquire():
        return 0

    runtime = create_runtime(qt_args, single_instance=guard)
    if runtime.tray.is_available:
        runtime.tray.show()
    runtime.show_main_window()
    return runtime.app.exec()
