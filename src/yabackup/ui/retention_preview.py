"""Dry-run a retention policy and show which snapshots would go."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from yabackup.format import format_time
from yabackup.models import Repository, RetentionPolicy
from yabackup.restic.parser import ForgetGroup
from yabackup.ui.state import AppState


class RetentionPreviewDialog(QDialog):
    def __init__(
        self, state: AppState, repository: Repository, policy: RetentionPolicy, tag: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Retention preview")
        self.resize(640, 460)
        self.summary = QLabel("Calculating…")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Snapshot", "Time", "Reason"])
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.tree)
        layout.addWidget(buttons)
        try:
            client = state.client(repository)
        except RuntimeError as exc:
            self.summary.setText(str(exc))
            return
        self._task = state.tasks.start(
            lambda _task: client.forget_preview(policy, tag=tag),
            on_success=self._show,
            on_failure=lambda message: self.summary.setText(f"Failed: {message}"),
        )

    def _show(self, groups: list[ForgetGroup]) -> None:
        keep = sum(len(g.keep) for g in groups)
        remove = sum(len(g.remove) for g in groups)
        self.summary.setText(f"{keep} snapshot(s) kept, {remove} would be removed.")
        for title, attr in (("Removed", "remove"), ("Kept", "keep")):
            parent = QTreeWidgetItem([title])
            self.tree.addTopLevelItem(parent)
            for group in groups:
                for snapshot in getattr(group, attr):
                    reasons = ", ".join(group.reasons.get(snapshot.id, []))
                    parent.addChild(
                        QTreeWidgetItem([snapshot.short_id, format_time(snapshot.time), reasons])
                    )
            parent.setExpanded(True)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
