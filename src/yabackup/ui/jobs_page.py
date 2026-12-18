"""Jobs page: list jobs, edit them, run now, watch progress."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from yabackup.format import format_bytes, format_time
from yabackup.history import RunRecord, RunStatus
from yabackup.models import BackupJob, new_id, to_dict
from yabackup.scheduler import SchedulerError
from yabackup.scheduler.calendar import describe as describe_schedule
from yabackup.ui import theme
from yabackup.ui.dry_run_dialog import DryRunDialog
from yabackup.ui.guides import page_header
from yabackup.ui.job_dialog import JobDialog
from yabackup.ui.progress import ProgressCard
from yabackup.ui.state import AppState
from yabackup.ui.tasks import Task
from yabackup.ui.widgets import (
    Card,
    button,
    confirm,
    page_layout,
    show_error,
    style_table,
)

STATUS_TOKENS = {
    RunStatus.SUCCESS: "success",
    RunStatus.WARNING: "warning",
    RunStatus.FAILED: "danger",
    RunStatus.CANCELLED: "muted",
}


def status_color(status: RunStatus) -> QColor:
    """Theme colour for a run result."""
    return theme.color(STATUS_TOKENS[status])

COLUMNS = ["Name", "Repository", "Sources", "Schedule", "Last run", "Result"]


def describe_result(record: RunRecord) -> str:
    if record.status in (RunStatus.SUCCESS, RunStatus.WARNING) and record.summary:
        added = format_bytes(record.summary.get("data_added_packed",
                                                record.summary.get("data_added", 0)))
        label = "OK" if record.status == RunStatus.SUCCESS else "Warnings"
        return f"{label} – {added} added"
    return record.status.value.capitalize()


class JobsPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.cards: dict[str, ProgressCard] = {}

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        style_table(self.table)
        self.table.doubleClicked.connect(self.edit_job)
        self.table.itemSelectionChanged.connect(self._update_buttons)

        self.new_button = button("New job…", "plus")
        self.edit_button = button("Edit…", "pencil")
        self.duplicate_button = button("Duplicate", "copy")
        self.delete_button = button("Delete", "trash", role="danger")
        self.dry_run_button = button(
            "Dry run…", "eye", tooltip="Show what would be backed up, without uploading"
        )
        self.dry_run_button.clicked.connect(self.dry_run_selected)
        self.run_button = button("Run now", "play", role="primary")
        self.run_button.setDefault(True)
        self.new_button.clicked.connect(self.new_job)
        self.edit_button.clicked.connect(self.edit_job)
        self.duplicate_button.clicked.connect(self.duplicate_job)
        self.delete_button.clicked.connect(self.delete_job)
        self.run_button.clicked.connect(self.run_selected)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for widget in (self.new_button, self.edit_button, self.duplicate_button,
                       self.delete_button):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(self.dry_run_button)
        buttons.addWidget(self.run_button)

        self.activity = QVBoxLayout()
        self.activity.setContentsMargins(0, 0, 0, 0)

        self.header = page_header(
            "Backup jobs", "getting-started",
            subtitle="What to back up, where to, how long to keep it and when to run.",
        )
        card = Card()
        card.addLayout(buttons)
        card.addWidget(self.table, 1)
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(card, 1)
        layout.addLayout(self.activity)

        state.config_changed.connect(self.refresh)
        state.history_changed.connect(self.refresh)
        state.job_started.connect(self._on_job_started)
        state.job_finished.connect(self._on_job_finished)
        self.refresh()

    # -- table ------------------------------------------------------------

    def refresh(self) -> None:
        selected = self.selected_job()
        jobs = self.state.config.jobs
        last_runs = self.state.history.last_runs()
        self.table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            try:
                repo_name = self.state.config.repository(job.repository_id).name
            except KeyError:
                repo_name = "(missing)"
            record = last_runs.get(job.id)
            schedule = describe_schedule(job.schedule) if job.schedule.enabled else "Manual"
            values = [
                job.name, repo_name, ", ".join(job.sources), schedule,
                format_time(record.started_at) if record else "Never",
                describe_result(record) if record else "",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, job.id)
                if column == 5 and record:
                    item.setForeground(status_color(record.status))
                    item.setToolTip(record.message)
                self.table.setItem(row, column, item)
            if selected and job.id == selected.id:
                self.table.selectRow(row)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._update_buttons()

    def selected_job(self) -> BackupJob | None:
        model = self.table.selectionModel()
        rows = model.selectedRows() if model else []
        if not rows:
            return None
        job_id = self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        try:
            return self.state.config.job(job_id)
        except KeyError:
            return None

    def _update_buttons(self) -> None:
        job = self.selected_job()
        for widget in (self.edit_button, self.duplicate_button, self.delete_button,
                       self.dry_run_button):
            widget.setEnabled(job is not None)
        self.run_button.setEnabled(job is not None and job.id not in self.state.running_jobs)

    # -- editing ----------------------------------------------------------

    def new_job(self) -> None:
        if not self.state.config.repositories:
            show_error(self, "No repository", "Add a repository first (Repositories page).")
            return
        dialog = JobDialog(self.state, None, self)
        if dialog.exec():
            self._save(dialog.result_job())

    def edit_job(self) -> None:
        job = self.selected_job()
        if job:
            dialog = JobDialog(self.state, job, self)
            if dialog.exec():
                self._save(dialog.result_job())

    def duplicate_job(self) -> None:
        job = self.selected_job()
        if not job:
            return
        data = to_dict(job)
        data.update(id=new_id(), name=f"{job.name} (copy)")
        copy = BackupJob.from_dict(data)
        copy.schedule.enabled = False
        self._save(copy)

    def _save(self, job: BackupJob) -> None:
        self.state.save_job(job)
        try:
            self.state.scheduler.apply(job)
        except SchedulerError as exc:
            show_error(self, "Schedule not installed", str(exc))

    def delete_job(self) -> None:
        job = self.selected_job()
        if job and confirm(
            self, "Delete job",
            f"Delete the job '{job.name}'?\n\nSnapshots already in the repository are kept.",
        ):
            try:
                self.state.delete_job(job)
            except SchedulerError as exc:
                show_error(self, "Could not remove schedule", str(exc))

    # -- running ----------------------------------------------------------

    def run_selected(self) -> None:
        job = self.selected_job()
        if job:
            self.run_job(job)

    def dry_run_selected(self) -> None:
        job = self.selected_job()
        if job:
            DryRunDialog(self.state, job, self).exec()

    def run_job(self, job: BackupJob) -> None:
        try:
            self.state.run_job(job)
        except (RuntimeError, KeyError) as exc:
            show_error(self, "Cannot start backup", str(exc))
        self._update_buttons()

    def _on_job_started(self, job_id: str, task: Task) -> None:
        old = self.cards.pop(job_id, None)
        if old:
            old.deleteLater()
        job = self.state.config.job(job_id)
        card = ProgressCard(f"Backing up: {job.name}", task)
        card.closed.connect(lambda jid=job_id: self._dismiss(jid))
        task.signals.failed.connect(lambda message, c=card: self._task_crashed(c, message))
        self.cards[job_id] = card
        self.activity.addWidget(card)

    def _task_crashed(self, card: ProgressCard, message: str) -> None:
        card.finish("Failed")
        show_error(self, "Backup failed", message)
        self._update_buttons()

    def _on_job_finished(self, record: RunRecord) -> None:
        card = self.cards.get(record.job_id)
        if card:
            text = {
                RunStatus.SUCCESS: "✔ Finished",
                RunStatus.WARNING: "⚠ Finished with warnings",
                RunStatus.FAILED: "✘ Failed",
                RunStatus.CANCELLED: "Cancelled",
            }[record.status]
            card.finish(text)
            if record.summary:
                card.show_summary(record.summary)
            if record.message:
                card.current.setText(record.message.splitlines()[0])
                card.current.setToolTip(record.message)
        self._update_buttons()

    def _dismiss(self, job_id: str) -> None:
        card = self.cards.pop(job_id, None)
        if card:
            card.deleteLater()
