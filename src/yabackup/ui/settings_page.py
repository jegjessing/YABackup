"""Settings page: restic binary, notifications, tray behaviour, autostart."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from yabackup import __version__, autostart, paths
from yabackup.restic.installer import check_restic
from yabackup.ui.state import AppState
from yabackup.ui.widgets import PathEdit, heading, hint


class SettingsPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        settings = state.config.settings

        self.restic_path = PathEdit(directory=False)
        self.restic_path.setText(settings.restic_path)
        self.restic_path.setPlaceholderText("Auto-detect from PATH")
        self.restic_status = QLabel()
        self.restic_status.setWordWrap(True)
        detect = QPushButton("Detect")
        detect.clicked.connect(self._detect)

        self.cache_dir = PathEdit(directory=True)
        self.cache_dir.setText(settings.cache_dir)
        self.cache_dir.setPlaceholderText("restic default (~/.cache/restic)")

        self.notifications = QCheckBox("Show desktop notifications when backups finish")
        self.notifications.setChecked(settings.notifications)
        self.close_to_tray = QCheckBox("Keep running in the system tray when the window closes")
        self.close_to_tray.setChecked(settings.close_to_tray)
        self.start_on_login = QCheckBox(
            "Start YABackup automatically when I log in (minimized to tray)"
        )
        self.start_on_login.setChecked(autostart.is_enabled())

        save = QPushButton("Save settings")
        save.clicked.connect(self.save)
        self.saved = QLabel()

        restic_row = QHBoxLayout()
        restic_row.addWidget(self.restic_path, 1)
        restic_row.addWidget(detect)

        form = QFormLayout()
        form.addRow("restic binary", restic_row)
        form.addRow("", self.restic_status)
        form.addRow("Cache folder", self.cache_dir)
        form.addRow("", self.notifications)
        form.addRow("", self.close_to_tray)
        form.addRow("", self.start_on_login)

        buttons = QHBoxLayout()
        buttons.addWidget(save)
        buttons.addWidget(self.saved)
        buttons.addStretch()

        layout = QVBoxLayout(self)
        layout.addWidget(heading("Settings"))
        layout.addLayout(form)
        layout.addLayout(buttons)
        layout.addSpacing(20)
        layout.addWidget(hint(
            f"YABackup {__version__}. Configuration: {paths.config_dir()}  ·  "
            f"History and log: {paths.data_dir()}  ·  Passwords: system keyring."
        ))
        layout.addStretch()
        self._detect()
        state.restic_changed.connect(self._restic_installed)

    def _detect(self) -> None:
        status = check_restic(self.restic_path.text())
        if not status.ok:
            self.restic_status.setStyleSheet("color: #c0392b;")
            self.restic_status.setText(status.problem)
            return
        self.restic_status.setStyleSheet("color: green;")
        self.restic_status.setText(f"{status.version}\n{status.path}")

    def _restic_installed(self) -> None:
        self.restic_path.setText(self.state.config.settings.restic_path)
        self._detect()

    def save(self) -> None:
        settings = self.state.config.settings
        settings.restic_path = self.restic_path.text()
        settings.cache_dir = self.cache_dir.text()
        settings.notifications = self.notifications.isChecked()
        settings.close_to_tray = self.close_to_tray.isChecked()
        self.state.save()
        autostart.set_enabled(self.start_on_login.isChecked())
        self.state.restic_changed.emit()
        self.saved.setText("Saved.")
        self._detect()
