"""Settings page: appearance, restic binary, notifications, tray behaviour, autostart."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from yabackup import __version__, autostart, paths, system
from yabackup.restic.installer import check_restic
from yabackup.ui import theme
from yabackup.ui.state import AppState
from yabackup.ui.widgets import Card, PageHeader, PathEdit, button, hint, page_layout


class SettingsPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        settings = state.config.settings

        self.theme = QComboBox()
        for mode, label in theme.MODES.items():
            self.theme.addItem(label, mode)
        self.theme.setCurrentIndex(max(self.theme.findData(settings.theme), 0))
        self.theme.currentIndexChanged.connect(self._theme_changed)
        self.theme.setMaximumWidth(260)

        self.restic_path = PathEdit(directory=False)
        self.restic_path.setText(settings.restic_path)
        self.restic_path.setPlaceholderText("Auto-detect from PATH")
        self.restic_status = QLabel()
        self.restic_status.setWordWrap(True)
        detect = QPushButton("Detect")
        detect.clicked.connect(self._detect)

        self.cache_dir = PathEdit(directory=True)
        self.cache_dir.setText(settings.cache_dir)
        self.cache_dir.setPlaceholderText(f"restic default ({system.restic_cache_hint()})")

        self.notifications = QCheckBox("Show desktop notifications when backups finish")
        self.notifications.setChecked(settings.notifications)
        self.close_to_tray = QCheckBox("Keep running in the system tray when the window closes")
        self.close_to_tray.setChecked(settings.close_to_tray)
        self.start_on_login = QCheckBox(
            "Start YABackup automatically when I log in (minimized to tray)"
        )
        self.start_on_login.setChecked(autostart.is_enabled())

        save = button("Save settings", role="primary")
        save.clicked.connect(self.save)
        self.saved = QLabel()
        theme.set_role(self.saved, "muted")

        restic_row = QHBoxLayout()
        restic_row.addWidget(self.restic_path, 1)
        restic_row.addWidget(detect)

        appearance = Card("Appearance")
        appearance_form = _form()
        appearance_form.addRow(_label("Theme"), self.theme)
        appearance.addLayout(appearance_form)
        appearance.addWidget(hint("Follow system switches between light and dark "
                                  "together with your desktop."))

        restic = Card("restic")
        form = _form()
        form.addRow(_label("restic binary"), restic_row)
        form.addRow("", self.restic_status)
        form.addRow(_label("Cache folder"), self.cache_dir)
        restic.addLayout(form)

        desktop = Card("Desktop")
        for checkbox in (self.notifications, self.close_to_tray, self.start_on_login):
            desktop.addWidget(checkbox)

        buttons = QHBoxLayout()
        buttons.addWidget(save)
        buttons.addWidget(self.saved)
        buttons.addStretch()

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 4, 0)
        body_layout.setSpacing(16)
        for card in (appearance, restic, desktop):
            body_layout.addWidget(card)
        body_layout.addLayout(buttons)
        body_layout.addWidget(hint(
            f"YABackup {__version__}. Configuration: {paths.config_dir()}  ·  "
            f"History and log: {paths.data_dir()}  ·  Passwords: system keyring."
        ))
        body_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)

        self.header = PageHeader(
            "Settings", "How YABackup looks, finds restic and behaves on your desktop."
        )
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(scroll, 1)
        self._detect()
        state.restic_changed.connect(self._restic_installed)

    def _detect(self) -> None:
        status = check_restic(self.restic_path.text())
        if not status.ok:
            theme.set_role(self.restic_status, "danger")
            self.restic_status.setText(status.problem)
            return
        theme.set_role(self.restic_status, "success")
        self.restic_status.setText(f"{status.version}\n{status.path}")

    def _theme_changed(self) -> None:
        """Apply and store the theme right away, like a live preview."""
        mode = self.theme.currentData()
        theme.apply(mode)
        self.state.config.settings.theme = mode
        self.state.store.save(self.state.config)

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


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setHorizontalSpacing(16)
    form.setVerticalSpacing(10)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return form


def _label(text: str) -> QLabel:
    """Form label with a fixed width, so fields line up across cards."""
    label = QLabel(text)
    label.setMinimumWidth(110)
    return label
