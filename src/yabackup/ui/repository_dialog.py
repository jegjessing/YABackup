"""Add / edit a repository: backend specific form, password, connection test."""

from __future__ import annotations

import copy

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from yabackup.models import Compression, Repository
from yabackup.restic.backends import BACKENDS, BackendKind, backend_spec, missing_fields
from yabackup.restic.client import ResticClient
from yabackup.secrets import PASSWORD_FIELD, SecretStore
from yabackup.ui.guides import help_button
from yabackup.ui.state import AppState
from yabackup.ui.widgets import PathEdit, hint

BACKEND_GUIDES = {
    BackendKind.SFTP: "synology-sftp",
    BackendKind.REST: "synology-rest-server",
    BackendKind.S3: "cloud-storage",
    BackendKind.B2: "cloud-storage",
    BackendKind.AZURE: "cloud-storage",
    BackendKind.GCS: "cloud-storage",
    BackendKind.RCLONE: "rclone",
}


class OverlaySecretStore:
    """Unsaved secrets from the dialog, falling back to the real store."""

    def __init__(self, base: SecretStore, overrides: dict[str, str], repository_id: str) -> None:
        self.base = base
        self.overrides = overrides
        self.repository_id = repository_id

    def get(self, repository_id: str, field: str) -> str | None:
        if repository_id == self.repository_id and self.overrides.get(field):
            return self.overrides[field]
        return self.base.get(repository_id, field)

    def set(self, repository_id: str, field: str, value: str) -> None:
        raise NotImplementedError

    def delete(self, repository_id: str, field: str) -> None:
        raise NotImplementedError


class RepositoryDialog(QDialog):
    def __init__(
        self, state: AppState, repository: Repository | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.is_new = repository is None
        # Work on a copy so Cancel never leaves half-edited values behind.
        self.repository = copy.deepcopy(repository) if repository else Repository(name="")
        self.setWindowTitle("Add repository" if self.is_new else "Edit repository")
        self.setMinimumWidth(560)
        self._field_widgets: dict[str, QWidget] = {}
        self._test_task = None

        self.name = QLineEdit(self.repository.name)
        self.name.setPlaceholderText("e.g. NAS, USB disk, Backblaze")
        self.backend = QComboBox()
        for kind, spec in BACKENDS.items():
            self.backend.addItem(spec.label, kind)
        self.backend.setCurrentIndex(self.backend.findData(self.repository.backend))
        self.backend.setEnabled(self.is_new)
        self.backend.currentIndexChanged.connect(self._rebuild_backend_form)

        top = QFormLayout()
        top.addRow("Name", self.name)
        top.addRow("Storage type", self.backend)

        self.backend_box = QGroupBox("Location")
        self.backend_form = QFormLayout(self.backend_box)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.backend_box)
        layout.addWidget(self._build_mode_box())
        layout.addWidget(self._build_security_box())
        layout.addWidget(self._build_options_box())

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.test_button = QPushButton("Test connection")
        self.test_button.clicked.connect(self._test_connection)
        buttons.addButton(self.test_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(
            help_button(self._guide_slug, tooltip="Help for this storage type"),
            QDialogButtonBox.ButtonRole.HelpRole,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._rebuild_backend_form()

    # -- building ---------------------------------------------------------

    def _build_mode_box(self) -> QWidget:
        box = QGroupBox("Repository")
        self.create_new = QRadioButton("Create a new repository at this location")
        self.use_existing = QRadioButton("Connect to an existing repository")
        group = QButtonGroup(box)
        group.addButton(self.create_new)
        group.addButton(self.use_existing)
        # New repositories are usually created; edited ones usually exist already.
        (self.create_new if self.is_new else self.use_existing).setChecked(True)
        layout = QVBoxLayout(box)
        layout.addWidget(self.create_new)
        layout.addWidget(self.use_existing)
        layout.addWidget(hint(
            "A new repository should go in an empty or new folder, e.g. …/backup/restic. "
            "The folder is created if it does not exist."
        ))
        return box

    def _build_security_box(self) -> QWidget:
        box = QGroupBox("Encryption password")
        form = QFormLayout(box)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_confirm = QLineEdit()
        self.password_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        if not self.is_new:
            self.password.setPlaceholderText("Leave empty to keep the stored password")
        form.addRow("Password", self.password)
        form.addRow("Confirm", self.password_confirm)
        form.addRow(hint(
            "All data is encrypted with AES-256 using this password. It is stored "
            "in your system keyring. If you lose it, the backup cannot be recovered."
        ))
        return box

    def _build_options_box(self) -> QWidget:
        box = QGroupBox("Options")
        form = QFormLayout(box)
        self.compression = QComboBox()
        labels = {
            Compression.AUTO: "Auto (fast, recommended)",
            Compression.MAX: "Maximum (slower, smaller)",
            Compression.OFF: "Off",
        }
        for value, label in labels.items():
            self.compression.addItem(label, value)
        self.compression.setCurrentIndex(self.compression.findData(self.repository.compression))
        self.upload_limit = _limit_spin(self.repository.upload_limit_kib)
        self.download_limit = _limit_spin(self.repository.download_limit_kib)
        form.addRow("Compression", self.compression)
        form.addRow("Upload limit", self.upload_limit)
        form.addRow("Download limit", self.download_limit)
        return box

    def _guide_slug(self) -> str:
        return BACKEND_GUIDES.get(BackendKind(self.backend.currentData()), "choosing-storage")

    def _rebuild_backend_form(self) -> None:
        while self.backend_form.rowCount():
            self.backend_form.removeRow(0)
        self._field_widgets.clear()
        spec = backend_spec(self.backend.currentData())
        for spec_field in spec.fields:
            if spec_field.is_path:
                widget = PathEdit(directory=spec.kind == BackendKind.LOCAL)
            else:
                widget = QLineEdit()
            if spec_field.secret:
                widget.setEchoMode(QLineEdit.EchoMode.Password)
                if not self.is_new:
                    widget.setPlaceholderText("Leave empty to keep the stored value")
            else:
                widget.setText(self.repository.settings.get(spec_field.key, ""))
                if spec_field.placeholder:
                    widget.setPlaceholderText(spec_field.placeholder)
            label = spec_field.label + ("" if spec_field.required else " (optional)")
            self.backend_form.addRow(label, widget)
            self._field_widgets[spec_field.key] = widget
        if spec.kind == BackendKind.SFTP:
            self.backend_form.addRow(hint(
                "Uses your SSH configuration and keys (~/.ssh). "
                "Password logins are not supported; set up key based login first. "
                "Enter the path as SFTP sees it: on a Synology NAS your home folder is "
                "/home or /homes/<user>, not /var/services/homes/<user>."
            ))
        if spec.kind == BackendKind.RCLONE:
            self.backend_form.addRow(hint("Configure the remote first with 'rclone config'."))

    # -- values -----------------------------------------------------------

    def _values(self) -> tuple[dict[str, str], dict[str, str]]:
        """(non-secret settings, secret values) from the form."""
        spec = backend_spec(self.backend.currentData())
        settings, secrets = {}, {}
        for spec_field in spec.fields:
            value = self._field_widgets[spec_field.key].text().strip()
            if spec_field.secret:
                if value:
                    secrets[spec_field.key] = value
            else:
                settings[spec_field.key] = value
        if self.password.text():
            secrets[PASSWORD_FIELD] = self.password.text()
        return settings, secrets

    def _validate(self) -> str:
        if not self.name.text().strip():
            return "Please give the repository a name."
        settings, secrets = self._values()
        kind = self.backend.currentData()
        missing = [
            label for label in missing_fields(kind, {**settings, **secrets})
            if self.is_new or label not in self._secret_labels()
        ]
        if missing:
            return "Please fill in: " + ", ".join(missing)
        mismatch = self.password.text() != self.password_confirm.text()
        if mismatch and (self.should_initialize or self.password_confirm.text()):
            return "The passwords do not match."
        if self.is_new and not self.password.text():
            return "Please choose an encryption password."
        if self.should_initialize and self.password.text() and len(self.password.text()) < 8:
            return "Use a password of at least 8 characters."
        return ""

    def _secret_labels(self) -> set[str]:
        return {f.label for f in backend_spec(self.backend.currentData()).secret_fields}

    def result_repository(self) -> Repository:
        settings, _ = self._values()
        repo = self.repository
        repo.name = self.name.text().strip()
        repo.backend = BackendKind(self.backend.currentData())
        repo.settings = settings
        repo.compression = Compression(self.compression.currentData())
        repo.upload_limit_kib = self.upload_limit.value()
        repo.download_limit_kib = self.download_limit.value()
        return repo

    def result_secrets(self) -> dict[str, str]:
        return self._values()[1]

    @property
    def should_initialize(self) -> bool:
        return self.create_new.isChecked()

    # -- actions ----------------------------------------------------------

    def _test_connection(self) -> None:
        error = self._validate()
        if error:
            self._set_status(error, ok=False)
            return
        draft = self.result_repository()
        secrets = OverlaySecretStore(self.state.secrets, self.result_secrets(), draft.id)
        try:
            client = ResticClient(self.state.restic_binary(), draft, secrets)
        except RuntimeError as exc:
            self._set_status(str(exc), ok=False)
            return
        self.test_button.setEnabled(False)
        self._set_status("Connecting…", ok=None)
        self._test_task = self.state.tasks.start(
            lambda _task: client.test_connection(),
            on_success=lambda _r: self._set_status("Connected. Repository and password OK.", True),
            on_failure=self._test_failed,
        )
        self._test_task.signals.finished.connect(lambda: self.test_button.setEnabled(True))

    def _test_failed(self, message: str) -> None:
        if "no repository was found" not in message.lower():
            self._set_status(message, ok=False)
        elif self.should_initialize:
            self._set_status(
                "Logged in. There is no repository at this path yet; it will be created "
                "when you click Save.",
                ok=None,
            )
        else:
            self._set_status(
                "Logged in, but there is no repository at this path. Fix the path, or "
                "choose 'Create a new repository at this location' and click Save.",
                ok=False,
            )

    def _set_status(self, text: str, ok: bool | None) -> None:
        color = {True: "green", False: "#c0392b", None: "#b9770e"}[ok]
        self.status.setStyleSheet(f"color: {color};")
        self.status.setText(text)

    def accept(self) -> None:
        error = self._validate()
        if error:
            self._set_status(error, ok=False)
            return
        super().accept()


def _limit_spin(value: int) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(0, 10_000_000)
    spin.setSuffix(" KiB/s")
    spin.setSpecialValueText("Unlimited")
    spin.setValue(value)
    return spin
