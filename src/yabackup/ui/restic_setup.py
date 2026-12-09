"""Tell the user when restic is missing or too old, and offer to install it."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from yabackup.restic.installer import (
    ResticStatus,
    can_download,
    default_install_dir,
    download_restic,
)
from yabackup.ui.state import AppState

EXPLANATION = (
    "YABackup uses restic to do the actual backups (encryption, compression, "
    "upload). Nothing can be backed up, browsed or restored until it is available."
)


class ResticBanner(QFrame):
    """Shown above every page while restic is unusable."""

    fix_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            "ResticBanner { background: #fdecea; border: 1px solid #e0b4b4; border-radius: 4px; }"
            "QLabel { color: #8a1c1c; }"
        )
        self.label = QLabel()
        self.label.setWordWrap(True)
        button = QPushButton("Fix…")
        button.clicked.connect(self.fix_requested.emit)
        layout = QHBoxLayout(self)
        layout.addWidget(self.label, 1)
        layout.addWidget(button)
        self.hide()

    def show_status(self, status: ResticStatus) -> None:
        self.label.setText(f"<b>restic is not ready.</b> {status.problem}")
        self.setVisible(not status.ok)


class ResticSetupDialog(QDialog):
    open_settings = Signal()

    def __init__(self, state: AppState, status: ResticStatus, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.setWindowTitle("restic is needed")
        self.setMinimumWidth(520)

        message = QLabel(f"<b>{status.problem}</b><br><br>{EXPLANATION}")
        message.setWordWrap(True)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()

        buttons = QDialogButtonBox()
        self.download_button = buttons.addButton(
            "Download and install", QDialogButtonBox.ButtonRole.AcceptRole
        )
        settings_button = buttons.addButton(
            "Choose restic binary…", QDialogButtonBox.ButtonRole.ActionRole
        )
        later = buttons.addButton("Later", QDialogButtonBox.ButtonRole.RejectRole)
        self.download_button.clicked.connect(self._download)
        settings_button.clicked.connect(self._choose)
        later.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(message)
        if can_download():
            text = (
                "Download the latest official release from GitHub, check its SHA-256 "
                f"checksum and install it to {default_install_dir() / 'restic'}."
            )
        else:
            self.download_button.hide()
            text = "Install restic 0.17 or newer from https://restic.net, then choose it here."
        details = QLabel(text)
        details.setWordWrap(True)
        layout.addWidget(details)
        layout.addWidget(self.progress)
        layout.addWidget(self.result_label)
        layout.addWidget(buttons)

    def _choose(self) -> None:
        self.open_settings.emit()
        self.reject()

    def _download(self) -> None:
        self.download_button.setEnabled(False)
        self.progress.show()
        self.result_label.setText("Downloading…")
        self.state.tasks.start(
            lambda _task: download_restic(), on_success=self._installed, on_failure=self._failed
        )

    def _installed(self, path) -> None:
        self.progress.hide()
        self.state.config.settings.restic_path = str(path)
        self.state.save()
        self.state.restic_changed.emit()
        status = self.state.restic_status()
        if status.ok:
            self.accept()
        else:
            self._failed(status.problem)

    def _failed(self, message: str) -> None:
        self.progress.hide()
        self.download_button.setEnabled(True)
        self.result_label.setStyleSheet("color: #c0392b;")
        self.result_label.setText(f"Download failed: {message}")
