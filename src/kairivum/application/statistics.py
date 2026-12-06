"""Deterministic local work-history statistics derived from stored sessions.

Confirmed reporting rules (see ``docs/decisions.md``):
- Weeks start on Monday (ISO week).
- Each finalized session's active duration is attributed to its local end date.
- All totals are derived directly from ``SessionRepository`` (single source of truth).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from kairivum.domain.formatting import format_remaining
from kairivum.domain.models import SessionOutcome
from kairivum.infrastructure.session_repository import SessionRecord, SessionRepository


@dataclass(frozen=True)
class PeriodStats:
    """Aggregated totals for a single reporting period."""

    session_count: int
    completed_count: int
    stopped_count: int
    total_active_ms: int

    @property
    def total_active_seconds(self) -> int:
        return self.total_active_ms // 1000

    @property
    def formatted_total(self) -> str:
        return format_remaining(self.total_active_seconds)


@dataclass(frozen=True)
class StatisticsSummary:
    """Daily, weekly, monthly, and all-time totals for a reference local date."""

    reference_date: date
    daily: PeriodStats
    weekly: PeriodStats
    monthly: PeriodStats
    all_time: PeriodStats


def _aggregate(records: list[SessionRecord]) -> PeriodStats:
    completed = sum(1 for r in records if r.outcome is SessionOutcome.COMPLETED)
    stopped = sum(1 for r in records if r.outcome is SessionOutcome.STOPPED)
    total_ms = sum(r.active_duration_ms for r in records)
    return PeriodStats(
        session_count=len(records),
        completed_count=completed,
        stopped_count=stopped,
        total_active_ms=total_ms,
    )


def _local_tz(explicit_tz: tzinfo | None) -> tzinfo:
    if explicit_tz is not None:
        return explicit_tz
    tz = datetime.now().astimezone().tzinfo
    assert tz is not None
    return tz


class StatisticsService:
    """Computes daily, weekly (Mon–Sun), and monthly totals from ``SessionRepository``."""

    def __init__(self, repository: SessionRepository) -> None:
        self._repository = repository

    def compute(
        self,
        *,
        reference_date: date | None = None,
        local_tz: tzinfo | None = None,
    ) -> StatisticsSummary:
        tz = _local_tz(local_tz)
        ref_date = (
            reference_date
            if reference_date is not None
            else datetime.now(tz).date()
        )

        week_start = ref_date - timedelta(days=ref_date.weekday())
        week_end = week_start + timedelta(days=6)

        sessions = self._repository.list_sessions()

        daily_records: list[SessionRecord] = []
        weekly_records: list[SessionRecord] = []
        monthly_records: list[SessionRecord] = []

        for record in sessions:
            local_end_date = record.ended_at_utc.astimezone(tz).date()
            if local_end_date == ref_date:
                daily_records.append(record)
            if week_start <= local_end_date <= week_end:
                weekly_records.append(record)
            if (local_end_date.year, local_end_date.month) == (ref_date.year, ref_date.month):
                monthly_records.append(record)

        return StatisticsSummary(
            reference_date=ref_date,
            daily=_aggregate(daily_records),
            weekly=_aggregate(weekly_records),
            monthly=_aggregate(monthly_records),
            all_time=_aggregate(sessions),
        )
