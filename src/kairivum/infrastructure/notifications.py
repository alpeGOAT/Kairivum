"""Completion notification and audio orchestration service."""

from __future__ import annotations

from typing import Protocol

from kairivum.domain.formatting import format_remaining
from kairivum.domain.models import SessionOutcome, TerminalEvent
from kairivum.infrastructure.audio import AudioPlayer


class DesktopNotifier(Protocol):
    """Testable local desktop notification interface."""

    def notify_completion(self, title: str, message: str) -> bool:
        """Request a local desktop notification; returns True if dispatched."""
        ...


class NotificationService:
    """Triggers at most one local notification + chime per naturally completed session.

    Failures in notification or audio playback are isolated so they never
    corrupt timer state or prevent subsequent handlers from running.
    """

    def __init__(
        self,
        notifier: DesktopNotifier | None = None,
        audio_player: AudioPlayer | None = None,
    ) -> None:
        self._notifier = notifier
        self._audio_player = audio_player
        self._notified_session_ids: set[str] = set()

    def handle_terminal_event(self, event: TerminalEvent) -> bool:
        """Respond to a terminal event. Only natural COMPLETED sessions trigger alerts."""
        if event.outcome is not SessionOutcome.COMPLETED:
            return False
        if event.session_id in self._notified_session_ids:
            return False

        self._notified_session_ids.add(event.session_id)

        title = "Kairivum — Timer Complete"
        duration_label = format_remaining(event.configured_duration_seconds)
        if event.task_name:
            message = f"{event.task_name} ({duration_label}) finished."
        else:
            message = f"Countdown ({duration_label}) finished."

        if self._notifier is not None:
            try:
                self._notifier.notify_completion(title, message)
            except Exception:
                pass

        if self._audio_player is not None:
            try:
                self._audio_player.play_completion_chime()
            except Exception:
                pass

        return True
