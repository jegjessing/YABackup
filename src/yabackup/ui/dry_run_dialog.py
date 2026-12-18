"""Show what a backup job would do, without uploading anything."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from yabackup.format import format_bytes
from yabackup.models import BackupJob
from yabackup.restic.parser import Excluded, Progress, Verbose, last_summary
from yabackup.ui import theme
from yabackup.ui.guides import help_button
from yabackup.ui.state import AppState
from yabackup.ui.tasks import Task

NEW, CHANGED, UNCHANGED, EXCLUDED = "New", "Changed", "Unchanged", "Excluded"
ACTIONS = {"new": NEW, "modified": CHANGED, "unchanged": UNCHANGED}
COLOR_TOKENS = {NEW: "success", CHANGED: "accent_text", UNCHANGED: "muted", EXCLUDED: "danger"}
FILTERS = {
    "New and changed": {NEW, CHANGED},
    "All included": {NEW, CHANGED, UNCHANGED},
    "New": {NEW},
    "Changed": {CHANGED},
    "Unchanged": {UNCHANGED},
    "Excluded": {EXCLUDED},
}
MAX_ROWS = 300_000  # keep the list responsive; counts stay exact beyond this
BATCH_SECONDS = 0.25


@dataclass
class Row:
    status: str
    path: str
    size: int


def row_for(event: Verbose | Excluded) -> Row | None:
    """Files only; folders are implied by their files (excluded folders are kept)."""
    if isinstance(event, Excluded):
        return Row(EXCLUDED, event.item, 0)
    status = ACTIONS.get(event.action)
    if status is None or event.item.endswith(("/", "\\")):  # a folder
        return None
    return Row(status, event.item, event.data_size)


class DryRunModel(QAbstractTableModel):
    HEADERS = ("Status", "Path", "Size")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[Row] = []

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return 3

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = self.rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return row.status
            if column == 1:
                return row.path
            return format_bytes(row.size) if row.size else ""
        if role == Qt.ItemDataRole.UserRole:  # sort key
            return (row.status, row.path, row.size)[column]
        if role == Qt.ItemDataRole.ForegroundRole and column == 0:
            return theme.color(COLOR_TOKENS[row.status])
        if role == Qt.ItemDataRole.ToolTipRole and column == 1:
            return row.path
        return None

    def append(self, rows: list[Row]) -> None:
        if not rows:
            return
        start = len(self.rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        self.rows.extend(rows)
        self.endInsertRows()


class DryRunFilter(QSortFilterProxyModel):
    def __init__(self) -> None:
        super().__init__()
        self.statuses = FILTERS["New and changed"]
        self.text = ""
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def set_filter(self, statuses: set[str], text: str) -> None:
        self.beginFilterChange()
        self.statuses = statuses
        self.text = text.lower()
        self.endFilterChange()

    def filterAcceptsRow(self, source_row, source_parent) -> bool:
        row = self.sourceModel().rows[source_row]
        return row.status in self.statuses and (not self.text or self.text in row.path.lower())


class DryRunDialog(QDialog):
    def __init__(self, state: AppState, job: BackupJob, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.job = copy.deepcopy(job)  # unsaved edits from the job dialog are fine
        self.counts = {NEW: 0, CHANGED: 0, UNCHANGED: 0, EXCLUDED: 0}
        self.new_bytes = 0
        self.task: Task | None = None
        self.setWindowTitle(f"Dry run – {job.name or 'new job'}")
        self.resize(900, 600)

        intro = QLabel(
            f"What a backup of <b>{job.name or 'this job'}</b> would do right now. "
            "Nothing is uploaded or changed."
        )
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.status = QLabel("Scanning…")

        self.filter = QComboBox()
        self.filter.addItems(list(FILTERS))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by path…")
        self.search.setClearButtonEnabled(True)
        self.filter.currentTextChanged.connect(self._apply_filter)
        self.search.textChanged.connect(self._apply_filter)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Show"))
        filters.addWidget(self.filter)
        filters.addWidget(self.search, 1)

        self.model = DryRunModel()
        self.proxy = DryRunFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(0, self.fontMetrics().horizontalAdvance(UNCHANGED) + 40)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)
        buttons.addButton(
            help_button("exclusions", tooltip="How to exclude files"),
            QDialogButtonBox.ButtonRole.HelpRole,
        )
        layout.addWidget(buttons)
        self._start()

    # -- running ----------------------------------------------------------

    def _start(self) -> None:
        try:
            client = self.state.client(self.state.config.repository(self.job.repository_id))
        except (RuntimeError, KeyError) as exc:
            self._failed(str(exc))
            return
        job = self.job

        def work(task: Task) -> dict:
            batch: list[Verbose | Excluded] = []
            last_flush = time.monotonic()

            def on_event(event) -> None:
                nonlocal last_flush
                if isinstance(event, (Verbose, Excluded)):
                    batch.append(event)
                elif isinstance(event, Progress):
                    task.emit_event(event)
                now = time.monotonic()
                if batch and now - last_flush > BATCH_SECONDS:
                    task.emit_event(list(batch))
                    batch.clear()
                    last_flush = now

            result = client.backup(job, on_event=on_event, cancel=task.cancel_token,
                                   dry_run=True)
            if batch:
                task.emit_event(list(batch))
            return last_summary(result.stdout)

        self.task = self.state.tasks.start(work, on_success=self._finished,
                                           on_failure=self._failed)
        self.task.signals.event.connect(self._on_event)

    def _on_event(self, event) -> None:
        if isinstance(event, Progress):
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(event.percent_done * 1000))
            self.status.setText(f"Scanning… {event.files_done:,} / {event.total_files:,} files")
            return
        rows = []
        for item in event:
            row = row_for(item)
            if row is None:
                continue
            self.counts[row.status] += 1
            if row.status in (NEW, CHANGED):
                self.new_bytes += row.size
            if len(self.model.rows) + len(rows) < MAX_ROWS:
                rows.append(row)
        self.model.append(rows)
        self._show_counts()

    def _show_counts(self) -> None:
        counts = self.counts
        self.summary.setText(
            f"<b>{counts[NEW]:,}</b> new, <b>{counts[CHANGED]:,}</b> changed, "
            f"{counts[UNCHANGED]:,} unchanged, {counts[EXCLUDED]:,} excluded · "
            f"{format_bytes(self.new_bytes)} of new or changed file data"
        )

    def _finished(self, summary: dict) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        stored = summary.get("data_added_packed", summary.get("data_added"))
        text = "Done."
        if stored is not None:
            text += (f" About {format_bytes(stored)} would be uploaded "
                     "after deduplication and compression.")
        if len(self.model.rows) >= MAX_ROWS:
            text += f" Only the first {MAX_ROWS:,} files are listed; the counts are complete."
        self.status.setText(text)
        self._show_counts()

    def _failed(self, message: str) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        theme.set_role(self.status, "danger")
        self.status.setText(f"Dry run failed: {message.splitlines()[0]}")
        self.status.setToolTip(message)

    def _apply_filter(self) -> None:
        self.proxy.set_filter(FILTERS[self.filter.currentText()], self.search.text())

    def done(self, result: int) -> None:
        """Closing the window stops the scan and frees the (possibly long) list."""
        super().done(result)
        if self.task and self.state.tasks.is_running(self.task):
            self.task.cancel()
            self.task.signals.finished.connect(self.deleteLater)
        else:
            self.deleteLater()
