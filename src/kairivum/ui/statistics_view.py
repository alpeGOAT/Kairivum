"""Minimalist monochrome statistics view for daily, weekly, and monthly totals."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from kairivum.application.statistics import PeriodStats, StatisticsService
from kairivum.infrastructure.database import StorageError


class _PeriodRow(QFrame):
    """Single monochrome summary block for a reporting period."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statCard")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(2)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("statTitleLabel")
        left.addWidget(self.title_label)

        self.detail_label = QLabel("0 sessions", self)
        self.detail_label.setObjectName("fieldLabel")
        left.addWidget(self.detail_label)

        layout.addLayout(left, stretch=1)

        self.total_label = QLabel("00:00", self)
        self.total_label.setObjectName("statValueLabel")
        self.total_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        layout.addWidget(self.total_label)

    def update_stats(self, stats: PeriodStats) -> None:
        self.total_label.setText(stats.formatted_total)
        noun = "session" if stats.session_count == 1 else "sessions"
        self.detail_label.setText(
            f"{stats.session_count} {noun} ({stats.completed_count} completed, {stats.stopped_count} stopped)"
        )


class StatisticsView(QWidget):
    """Displays daily, weekly (Mon–Sun), and monthly focus totals from SQLite."""

    def __init__(
        self,
        statistics: StatisticsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._statistics = statistics

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 0)
        root.setSpacing(10)

        self.daily_row = _PeriodRow("Today", self)
        root.addWidget(self.daily_row)

        self.weekly_row = _PeriodRow("This Week (Mon–Sun)", self)
        root.addWidget(self.weekly_row)

        self.monthly_row = _PeriodRow("This Month", self)
        root.addWidget(self.monthly_row)

        self.note_label = QLabel(
            "Active focus time only (pauses excluded), attributed to each session's local completion date.",
            self,
        )
        self.note_label.setObjectName("prototypeNoticeLabel")
        self.note_label.setWordWrap(True)
        root.addWidget(self.note_label)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("statusLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        root.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        try:
            summary = self._statistics.compute()
            self.error_label.hide()
        except StorageError as exc:
            self.error_label.setText(str(exc))
            self.error_label.setProperty("error", True)
            self.error_label.show()
            return

        self.daily_row.update_stats(summary.daily)
        self.weekly_row.update_stats(summary.weekly)
        self.monthly_row.update_stats(summary.monthly)
