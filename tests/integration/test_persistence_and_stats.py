"""Phase 4 integration tests: SQLite persistence, statistics boundaries, deletion, and errors."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from PySide6.QtCore import QSettings

from kairivum.app import create_runtime
from kairivum.application.statistics import StatisticsService
from kairivum.domain.formatting import NS_PER_SECOND
from kairivum.domain.models import SessionOutcome, TerminalEvent, TimerState
from kairivum.infrastructure.database import CURRENT_SCHEMA_VERSION, StorageError
from kairivum.infrastructure.session_repository import SessionRepository
from kairivum.infrastructure.settings import SettingsService


class _SilentAudio:
    def play_completion_chime(self) -> bool:
        return True

    def play_button_click(self, *, is_start: bool = True) -> bool:
        return True


class _SilentNotifier:
    def notify_completion(self, title: str, message: str) -> bool:
        return True


def _make_event(
    session_id: str,
    *,
    outcome: SessionOutcome = SessionOutcome.COMPLETED,
    planned_s: int = 1500,
    active_s: int = 1500,
    task_name: str = "",
    started_utc: datetime | None = None,
    ended_utc: datetime | None = None,
) -> TerminalEvent:
    end = ended_utc or datetime(2026, 6, 8, 10, 0, 0, tzinfo=timezone.utc)
    start = started_utc or (end - timedelta(seconds=active_s))
    return TerminalEvent(
        session_id=session_id,
        outcome=outcome,
        configured_duration_seconds=planned_s,
        active_elapsed_ns=active_s * NS_PER_SECOND,
        remaining_ns=max(0, (planned_s - active_s) * NS_PER_SECOND),
        task_name=task_name,
        started_at_utc=start,
        ended_at_utc=end,
    )


def test_sqlite_round_trip_unicode_blank_duplicates_and_reopen(tmp_path) -> None:
    db_file = tmp_path / "kairivum.db"
    repo1 = SessionRepository(db_file)
    assert repo1.schema_version == CURRENT_SCHEMA_VERSION

    ev_unicode = _make_event("s-1", task_name="日本語の作業 — Café ☕", active_s=600, planned_s=600)
    ev_blank = _make_event(
        "s-2",
        outcome=SessionOutcome.STOPPED,
        task_name="",
        active_s=120,
        planned_s=600,
        ended_utc=datetime(2026, 6, 8, 11, 0, 0, tzinfo=timezone.utc),
    )

    assert repo1.save_terminal_event(ev_unicode) is True
    assert repo1.save_terminal_event(ev_unicode) is False  # duplicate prevented
    assert repo1.save_terminal_event(ev_blank) is True
    repo1.close()

    # Reopen fresh repository against same file -> history survives restart
    repo2 = SessionRepository(db_file)
    try:
        rows = repo2.list_sessions()
        assert len(rows) == 2
        assert rows[0].session_id == "s-2"
        assert rows[0].task_name is None
        assert rows[0].outcome is SessionOutcome.STOPPED
        assert rows[0].active_duration_ms == 120_000

        assert rows[1].session_id == "s-1"
        assert rows[1].task_name == "日本語の作業 — Café ☕"
        assert rows[1].outcome is SessionOutcome.COMPLETED
        assert rows[1].active_duration_ms == 600_000
    finally:
        repo2.close()


def test_statistics_daily_iso_weekly_monthly_and_midnight_timezone(tmp_path) -> None:
    repo = SessionRepository(tmp_path / "stats.db")
    try:
        # Local timezone UTC+03:00
        tz_plus3 = timezone(timedelta(hours=3))
        # Reference local date: Wednesday 2026-06-10
        # ISO week is Monday 2026-06-08 through Sunday 2026-06-14
        ref = date(2026, 6, 10)

        # 1. Ended Sunday 2026-06-07 22:30 UTC -> Monday 2026-06-08 01:30 UTC+3
        #    Must count in THIS ISO week (Mon) and THIS month, NOT today (Wed).
        repo.save_terminal_event(
            _make_event(
                "monday-after-midnight",
                active_s=600,
                ended_utc=datetime(2026, 6, 7, 22, 30, 0, tzinfo=timezone.utc),
            )
        )

        # 2. Ended Sunday 2026-06-07 18:00 UTC -> Sunday 2026-06-07 21:00 UTC+3
        #    Previous ISO week, same month -> monthly only!
        repo.save_terminal_event(
            _make_event(
                "prev-sunday",
                active_s=900,
                ended_utc=datetime(2026, 6, 7, 18, 0, 0, tzinfo=timezone.utc),
            )
        )

        # 3. Ended Wednesday 2026-06-10 09:00 UTC -> Wednesday 2026-06-10 12:00 UTC+3
        #    Counts in daily, weekly, and monthly!
        repo.save_terminal_event(
            _make_event(
                "today-stopped",
                outcome=SessionOutcome.STOPPED,
                active_s=300,
                planned_s=1500,
                ended_utc=datetime(2026, 6, 10, 9, 0, 0, tzinfo=timezone.utc),
            )
        )

        # 4. Previous month (2026-05-31 12:00 UTC) -> all_time only
        repo.save_terminal_event(
            _make_event(
                "last-month",
                active_s=1200,
                ended_utc=datetime(2026, 5, 31, 12, 0, 0, tzinfo=timezone.utc),
            )
        )

        stats = StatisticsService(repo).compute(reference_date=ref, local_tz=tz_plus3)
        assert stats.daily.session_count == 1
        assert stats.daily.stopped_count == 1
        assert stats.daily.total_active_seconds == 300
        assert stats.daily.formatted_total == "05:00"

        assert stats.weekly.session_count == 2
        assert stats.weekly.total_active_seconds == 900  # 600 + 300
        assert stats.weekly.formatted_total == "15:00"

        assert stats.monthly.session_count == 3
        assert stats.monthly.total_active_seconds == 1800  # 600 + 900 + 300
        assert stats.monthly.formatted_total == "30:00"

        assert stats.all_time.session_count == 4
        assert stats.all_time.total_active_seconds == 3000
    finally:
        repo.close()


def test_pause_exclusion_deletion_no_resurrection_and_ui_sync(
    qapp, fake_clock, tmp_path
) -> None:
    repo = SessionRepository(tmp_path / "full.db")
    settings = SettingsService(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=_SilentAudio(),
        notifier=_SilentNotifier(),
        tray_available_override=False,
        confirm_clear_history=lambda _count: True,
    )

    try:
        # Run 60s timer with a 300s pause in the middle -> active time must be 60s
        runtime.controller.start(60, task_name="Deep Focus")
        fake_clock.advance_seconds(20)
        runtime.controller.pause()
        fake_clock.advance_seconds(300)
        runtime.controller.resume()
        fake_clock.advance_seconds(40)
        runtime.controller.tick()

        # Reset while running -> must NOT persist
        runtime.controller.start(120, task_name="Cancelled")
        fake_clock.advance_seconds(15)
        runtime.controller.reset()

        # Partial stop -> must NOT persist (confirmed rule: completed sessions only)
        runtime.controller.start(120, task_name="Partial")
        fake_clock.advance_seconds(25)
        runtime.controller.stop()

        # Second completed session -> persists 30s
        runtime.controller.start(30, task_name="Quick Sprint")
        fake_clock.advance_seconds(30)
        runtime.controller.tick()

        assert runtime.main_window.history_view is not None
        assert runtime.main_window.statistics_view is not None

        records = repo.list_sessions()
        assert len(records) == 2
        assert runtime.main_window.history_view.list_widget.count() == 2
        # Active durations: 60s + 30s = 90s (pauses excluded, partial/cancelled excluded)
        assert sum(r.active_duration_ms for r in records) == 90_000

        # Delete first selected entry via HistoryView -> updates both views & no resurrection
        runtime.main_window.history_view.list_widget.setCurrentRow(0)
        runtime.main_window.history_view.delete_button.click()
        runtime.controller.tick()  # must not resurrect deleted session

        assert len(repo.list_sessions()) == 1
        assert runtime.main_window.history_view.list_widget.count() == 1

        # Clear all via HistoryView -> empties history & zeroes stats
        runtime.main_window.history_view.clear_all_button.click()
        assert len(repo.list_sessions()) == 0
        assert runtime.main_window.history_view.list_widget.count() == 0
        assert runtime.main_window.statistics_view.daily_row.total_label.text() == "00:00"
    finally:
        runtime.refresh_timer.stop()
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        repo.close()


def test_storage_failure_does_not_corrupt_timer_state(qapp, fake_clock, tmp_path) -> None:
    class FailingRepository(SessionRepository):
        def save_terminal_event(self, event: TerminalEvent) -> bool:
            raise StorageError("Simulated disk full")

    repo = FailingRepository(tmp_path / "fail.db")
    settings = SettingsService(QSettings(str(tmp_path / "f.ini"), QSettings.Format.IniFormat))
    runtime = create_runtime(
        [],
        clock=fake_clock,
        repository=repo,
        settings=settings,
        audio_player=_SilentAudio(),
        notifier=_SilentNotifier(),
        tray_available_override=False,
    )

    try:
        runtime.controller.start(10, task_name="Important")
        fake_clock.advance_seconds(10)
        runtime.controller.tick()

        # Timer state is still cleanly COMPLETED and 00:00, with visible storage error
        assert runtime.controller.snapshot.state is TimerState.COMPLETED
        assert runtime.controller.snapshot.formatted_remaining == "00:00"
        assert runtime.controller.snapshot.is_error is True
        assert "could not be saved" in runtime.controller.snapshot.status_message.lower()
    finally:
        runtime.refresh_timer.stop()
        runtime.floating_widget.close()
        runtime.tray.cleanup()
        runtime.main_window.allow_close()
        runtime.main_window.close()
        repo.close()
