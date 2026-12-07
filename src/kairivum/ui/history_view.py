"""Local work-history view with single-entry deletion and confirmed clear-all."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from kairivum.domain.formatting import format_remaining
from kairivum.infrastructure.database import StorageError
from kairivum.infrastructure.session_repository import SessionRecord, SessionRepository
from kairivum.ui.window_chrome import apply_dark_title_bar


class HistoryView(QWidget):
    """Displays locally stored finalized sessions and supports deletion."""

    def __init__(
        self,
        repository: SessionRepository,
        on_data_changed: Callable[[], None],
        *,
        confirm_clear: Callable[[int], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repository = repository
        self._on_data_changed = on_data_changed
        self._confirm_clear = confirm_clear if confirm_clear is not None else self._default_confirm_clear
        self._records: list[SessionRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 18, 0, 0)
        root.setSpacing(10)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("historyList")
        self.list_widget.setAccessibleName("Work session history")
        self.list_widget.currentRowChanged.connect(self._update_button_states)
        root.addWidget(self.list_widget, stretch=1)

        self.empty_label = QLabel("No recorded sessions yet.", self)
        self.empty_label.setObjectName("fieldLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)

        self.delete_button = QPushButton("Delete Selected", self)
        self.delete_button.setAccessibleName("Delete selected history entry")
        self.delete_button.clicked.connect(self._on_delete_selected)
        actions_row.addWidget(self.delete_button)

        self.clear_all_button = QPushButton("Clear All History", self)
        self.clear_all_button.setAccessibleName("Clear all work history")
        self.clear_all_button.clicked.connect(self._on_clear_all)
        actions_row.addWidget(self.clear_all_button)

        root.addLayout(actions_row)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("statusLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        self.refresh()

    def refresh(self) -> None:
        """Reload history items from SQLite."""
        self.list_widget.clear()
        try:
            self._records = self._repository.list_sessions()
            self._set_error("")
        except StorageError as exc:
            self._records = []
            self._set_error(str(exc))

        for record in self._records:
            local_end = record.ended_at_utc.astimezone()
            date_str = local_end.strftime("%Y-%m-%d %H:%M")
            raw_label = record.task_name if record.task_name else "Untitled"
            label = raw_label if len(raw_label) <= 20 else f"{raw_label[:19]}…"
            active_str = format_remaining(record.active_duration_ms // 1000)
            item = QListWidgetItem(f"{date_str}   {label:<20}   {active_str:>8}")
            item.setData(Qt.ItemDataRole.UserRole, record.session_id)
            self.list_widget.addItem(item)

        has_items = len(self._records) > 0
        self.list_widget.setVisible(has_items)
        self.empty_label.setVisible(not has_items)
        self._update_button_states()

    def _update_button_states(self, *_args) -> None:
        has_items = self.list_widget.count() > 0
        has_selection = self.list_widget.currentItem() is not None
        self.delete_button.setEnabled(has_items and has_selection)
        self.clear_all_button.setEnabled(has_items)

    def _on_delete_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        session_id = str(item.data(Qt.ItemDataRole.UserRole))
        try:
            self._repository.delete_session(session_id)
            self._set_error("")
        except StorageError as exc:
            self._set_error(str(exc))
            return
        self.refresh()
        self._on_data_changed()

    def _on_clear_all(self) -> None:
        count = len(self._records)
        if count == 0:
            return
        if not self._confirm_clear(count):
            return
        try:
            self._repository.clear_all()
            self._set_error("")
        except StorageError as exc:
            self._set_error(str(exc))
            return
        self.refresh()
        self._on_data_changed()

    def _default_confirm_clear(self, count: int) -> bool:
        dialog = QDialog(self)
        dialog.setWindowTitle("Clear All History")
        dialog.setModal(True)
        dialog.setMinimumWidth(300)
        apply_dark_title_bar(dialog)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(18)

        label = QLabel("Delete all previous sessions", dialog)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)

        yes_button = QPushButton("Yes", dialog)
        yes_button.clicked.connect(dialog.accept)
        buttons.addWidget(yes_button)

        cancel_button = QPushButton("Cancel", dialog)
        cancel_button.setDefault(True)
        cancel_button.clicked.connect(dialog.reject)
        buttons.addWidget(cancel_button)

        buttons.addStretch(1)
        layout.addLayout(buttons)

        return dialog.exec() == QDialog.DialogCode.Accepted

    def _set_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setProperty("error", bool(message))
        self.error_label.setVisible(bool(message))
        self.error_label.style().unpolish(self.error_label)
        self.error_label.style().polish(self.error_label)
