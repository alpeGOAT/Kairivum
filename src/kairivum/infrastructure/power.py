"""Windows sleep/hibernate power-event policy boundary.

Confirmed policy (see ``docs/decisions.md``):
Automatically pause an active countdown when Windows enters sleep/hibernate
(``WM_POWERBROADCAST`` / ``PBT_APMSUSPEND``) so suspended time is never counted
as active focus time.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray

from kairivum.application.controller import ApplicationController
from kairivum.domain.models import TimerState

WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004


class AutoPauseOnSuspendPolicy:
    """Isolated suspend policy that pauses a running countdown before system sleep."""

    def __init__(self, controller: ApplicationController) -> None:
        self._controller = controller

    def on_system_suspend(self) -> bool:
        """Pause if the timer is currently running; returns True if paused."""
        if self._controller.snapshot.state is not TimerState.RUNNING:
            return False
        self._controller.pause()
        return self._controller.snapshot.state is TimerState.PAUSED


def is_windows_suspend_message(message_id: int, wparam: int) -> bool:
    """Pure predicate identifying Windows sleep/hibernate suspend broadcasts."""
    return message_id == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND


class WindowsPowerEventFilter(QAbstractNativeEventFilter):
    """Qt native event filter listening for Windows ``PBT_APMSUSPEND`` events."""

    def __init__(self, on_suspend: Callable[[], object]) -> None:
        super().__init__()
        self._on_suspend = on_suspend

    def nativeEventFilter(self, eventType: QByteArray | bytes, message) -> tuple[bool, int]:  # type: ignore[override]
        if sys.platform != "win32":
            return False, 0

        event_bytes = bytes(eventType)
        if event_bytes != b"windows_generic_MSG":
            return False, 0

        try:
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if is_windows_suspend_message(int(msg.message), int(msg.wParam)):
                self._on_suspend()
        except Exception:
            # Never interfere with OS message dispatch if pointer inspection fails.
            pass

        return False, 0
