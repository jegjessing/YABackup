"""Choose where and how to restore files from a snapshot."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from yabackup.restic.client import ORIGINAL_LOCATION, RestoreRequest
from yabackup.restic.parser import Snapshot
from yabackup.ui import theme
from yabackup.ui.guides import help_button
from yabackup.ui.widgets import PathEdit, hint

OVERWRITE_CHOICES = {
    "if-changed": "Replace files that differ (recommended)",
    "if-newer": "Replace only if the backup copy is newer",
    "never": "Never replace existing files",
    "always": "Always replace",
}


class RestoreDialog(QDialog):
    def __init__(
        self, snapshot: Snapshot, includes: list[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.snapshot = snapshot
        self.includes = includes
        self.setWindowTitle(f"Restore from snapshot {snapshot.short_id}")
        self.setMinimumWidth(560)

        items = QListWidget()
        items.addItems(includes or ["Everything in the snapshot"])
        items.setMaximumHeight(110)

        self.to_original = QRadioButton("Original location")
        self.to_folder = QRadioButton("Into another folder (full paths are recreated inside)")
        group = QButtonGroup(self)
        group.addButton(self.to_original)
        group.addButton(self.to_folder)
        self.to_folder.setChecked(True)
        self.target = PathEdit(directory=True)
        self.target.setText(str(Path.home() / f"restore-{snapshot.short_id}"))
        self.to_original.toggled.connect(lambda on: self.target.setEnabled(not on))

        self.overwrite = QComboBox()
        for value, label in OVERWRITE_CHOICES.items():
            self.overwrite.addItem(label, value)
        self.verify = QCheckBox("Verify restored files afterwards")
        self.dry_run = QCheckBox("Dry run (show what would happen, change nothing)")
        self.warning = QLabel()
        theme.set_role(self.warning, "danger")
        self.warning.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Restore", items)
        form.addRow("", self.to_folder)
        form.addRow("Folder", self.target)
        form.addRow("", self.to_original)
        form.addRow("Existing files", self.overwrite)
        form.addRow("", self.verify)
        form.addRow("", self.dry_run)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Restore")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint(
            "Restoring to the original location may need permissions for system folders."
        ))
        layout.addWidget(self.warning)
        buttons.addButton(help_button("restoring"), QDialogButtonBox.ButtonRole.HelpRole)
        layout.addWidget(buttons)

    def request(self) -> RestoreRequest:
        target = ORIGINAL_LOCATION if self.to_original.isChecked() else self.target.text()
        return RestoreRequest(
            snapshot_id=self.snapshot.id,
            target=target,
            includes=list(self.includes),
            overwrite=self.overwrite.currentData(),
            verify=self.verify.isChecked(),
            dry_run=self.dry_run.isChecked(),
        )

    def accept(self) -> None:
        if self.to_folder.isChecked() and not self.target.text():
            self.warning.setText("Choose a folder to restore into.")
            return
        if (
            self.to_original.isChecked()
            and self.overwrite.currentData() == "always"
            and not self.dry_run.isChecked()
            and not self.warning.text()
        ):
            self.warning.setText(
                "This overwrites current files in their original place. "
                "Click Restore again to confirm."
            )
            return
        super().accept()
