"""History page: every backup run, manual or scheduled, with details."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from yabackup.format import format_bytes, format_duration, format_time
from yabackup.history import RunRecord
from yabackup.ui.guides import page_header
from yabackup.ui.jobs_page import status_color
from yabackup.ui.state import AppState
from yabackup.ui.widgets import Card, button, page_layout, style_table

COLUMNS = ["Started", "Job", "Trigger", "Duration", "Status", "Files", "Added", "Snapshot"]


class HistoryPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.records: list[RunRecord] = []

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        style_table(self.table)
        self.table.itemSelectionChanged.connect(self._show_details)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)

        self.details.setPlaceholderText("Select a run to see its details.")
        refresh = button("Refresh", "refresh-cw")
        refresh.clicked.connect(self.refresh)
        self.header = page_header(
            "History", "testing-backups",
            subtitle="Every backup run, scheduled or manual, and how it went.",
        )
        self.header.add_action(refresh)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.details)
        splitter.setSizes([400, 160])

        card = Card()
        card.addWidget(splitter, 1)
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(card, 1)

        state.history_changed.connect(self.refresh)
        self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()  # pick up runs made by scheduled timers

    def refresh(self) -> None:
        self.records = self.state.history.records()
        self.table.setRowCount(len(self.records))
        for row, record in enumerate(self.records):
            summary = record.summary
            values = [
                format_time(record.started_at),
                record.job_name,
                record.trigger,
                format_duration(record.duration_seconds),
                record.status.value.capitalize(),
                f"{summary.get('total_files_processed', 0):,}" if summary else "",
                format_bytes(summary.get("data_added_packed", summary.get("data_added")))
                if summary else "",
                record.snapshot_id[:8],
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 4:
                    item.setForeground(status_color(record.status))
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)

    def select_run(self, record: RunRecord) -> bool:
        """Select a run (matched by job and start time) and show its details."""
        self.refresh()
        for row, candidate in enumerate(self.records):
            if (candidate.job_id, candidate.started) == (record.job_id, record.started):
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0))
                return True
        return False

    def _show_details(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self.details.clear()
            return
        record = self.records[rows[0].row()]
        text = [f"{record.job_name}: {record.status.value} ({record.trigger})"]
        if record.message:
            text += ["", record.message]
        if record.summary:
            text += ["", json.dumps(record.summary, indent=2)]
        self.details.setPlainText("\n".join(text))
