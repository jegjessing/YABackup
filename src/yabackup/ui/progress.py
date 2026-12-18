"""Live progress card for a running backup or restore."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QWidget,
)

from yabackup.format import format_bytes, format_duration
from yabackup.restic.parser import ItemError, Progress, Summary
from yabackup.ui.tasks import Task


class ProgressCard(QFrame):
    closed = Signal()

    def __init__(self, title: str, task: Task, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.task = task
        self.errors: list[str] = []
        self.setObjectName("ProgressCard")

        self.title = QLabel(f"<b>{title}</b>")
        self.stage = QLabel("Starting…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)  # busy until the first status line
        self.details = QLabel()
        self.current = QLabel()
        self.current.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.current.setMinimumWidth(100)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel)

        grid = QGridLayout(self)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setVerticalSpacing(6)
        grid.addWidget(self.title, 0, 0)
        grid.addWidget(self.stage, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.bar, 1, 0, 1, 2)
        grid.addWidget(self.details, 2, 0, 1, 2)
        grid.addWidget(self.current, 3, 0, 1, 2)
        grid.addWidget(self.cancel_button, 0, 2, 2, 1)
        grid.setColumnStretch(0, 1)

        task.signals.event.connect(self.on_event)
        task.signals.stage.connect(self.stage.setText)

    def _cancel(self) -> None:
        self.task.cancel()
        self.cancel_button.setEnabled(False)
        self.stage.setText("Cancelling…")

    def on_event(self, event: object) -> None:
        if isinstance(event, Progress):
            self._show_progress(event)
        elif isinstance(event, ItemError):
            self.errors.append(f"{event.item}: {event.message}")
            self.current.setText(f"⚠ {len(self.errors)} file(s) could not be read")
        elif isinstance(event, Summary):
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000)

    def _show_progress(self, progress: Progress) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(progress.percent_done * 1000))
        speed = progress.bytes_done / progress.seconds_elapsed if progress.seconds_elapsed else 0
        parts = [
            f"{progress.files_done:,} / {progress.total_files:,} files",
            f"{format_bytes(progress.bytes_done)} / {format_bytes(progress.total_bytes)}",
        ]
        if speed:
            parts.append(f"{format_bytes(speed)}/s")
        if progress.seconds_remaining:
            parts.append(f"{format_duration(progress.seconds_remaining)} left")
        self.details.setText("   ·   ".join(parts))
        if progress.current_files and not self.errors:
            path = progress.current_files[0]
            metrics = self.current.fontMetrics()
            width = max(200, self.current.width())
            self.current.setText(
                metrics.elidedText(path, Qt.TextElideMode.ElideMiddle, width)
            )

    def show_summary(self, summary: dict) -> None:
        files = summary.get("total_files_processed", 0)
        new = summary.get("files_new", 0)
        changed = summary.get("files_changed", 0)
        added = format_bytes(summary.get("data_added_packed", summary.get("data_added", 0)))
        duration = format_duration(summary.get("total_duration", 0))
        self.details.setText(
            f"{files:,} files checked ({new:,} new, {changed:,} changed)   ·   "
            f"{added} stored   ·   took {duration}"
        )

    def finish(self, text: str) -> None:
        self.stage.setText(text)
        self.cancel_button.setText("Dismiss")
        self.cancel_button.setEnabled(True)
        self.cancel_button.clicked.disconnect()
        self.cancel_button.clicked.connect(self.closed.emit)
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 1)
            self.bar.setValue(0)
