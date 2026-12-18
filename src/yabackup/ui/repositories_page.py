"""Repositories page: add/edit/delete, initialize, check, unlock, stats."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from yabackup.format import format_bytes
from yabackup.models import Repository
from yabackup.restic.backends import backend_spec
from yabackup.restic.commands import repository_url
from yabackup.secrets import SecretError
from yabackup.ui.guides import page_header
from yabackup.ui.repository_dialog import RepositoryDialog
from yabackup.ui.state import AppState
from yabackup.ui.widgets import (
    Card,
    button,
    confirm,
    page_layout,
    show_error,
    style_table,
)


class RepositoriesPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Name", "Storage", "Location", "Jobs"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        style_table(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(self.edit_repository)
        self.table.itemSelectionChanged.connect(self._update_buttons)

        self.add_button = button("Add…", "plus", role="primary")
        self.edit_button = button("Edit…", "pencil")
        self.delete_button = button("Remove", "trash", role="danger")
        self.init_button = button("Initialize", "database")
        self.check_button = button("Check integrity", "shield-check")
        self.verify_button = button("Verify data (10%)", "circle-check")
        self.stats_button = button("Statistics", "chart-column")
        self.prune_button = button("Prune", "scissors")
        self.unlock_button = button("Unlock", "lock-open")
        self.add_button.clicked.connect(self.add_repository)
        self.edit_button.clicked.connect(self.edit_repository)
        self.delete_button.clicked.connect(self.delete_repository)
        self.init_button.clicked.connect(lambda: self.initialize())
        self.check_button.clicked.connect(lambda: self.check(""))
        self.verify_button.clicked.connect(lambda: self.check("10%"))
        self.stats_button.clicked.connect(self.statistics)
        self.prune_button.clicked.connect(self.prune)
        self.unlock_button.clicked.connect(self.unlock)
        self.verify_button.setToolTip("Download and verify a random 10% of the stored data")
        self.prune_button.setToolTip("Remove data no longer referenced by any snapshot")
        self.unlock_button.setToolTip("Remove stale locks left by a crashed restic process")

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for widget in (self.edit_button, self.delete_button):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(self.add_button)
        self._repo_buttons = (
            self.edit_button, self.delete_button, self.init_button, self.check_button,
            self.verify_button, self.stats_button, self.prune_button, self.unlock_button,
        )
        maintenance = QHBoxLayout()
        maintenance.setSpacing(8)
        for widget in self._repo_buttons[2:]:
            maintenance.addWidget(widget)
        maintenance.addStretch()

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(5000)
        self.output.setPlaceholderText("Results of maintenance tasks appear here.")

        self.header = page_header(
            "Repositories", "choosing-storage",
            subtitle="Encrypted places for your backups: a local disk, an SSH server "
                     "or cloud storage.",
        )
        repos = Card()
        repos.addLayout(buttons)
        repos.addWidget(self.table, 1)
        tools = Card("Maintenance")
        tools.addLayout(maintenance)
        tools.addWidget(self.output, 1)
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(repos, 3)
        layout.addWidget(tools, 2)

        state.config_changed.connect(self.refresh)
        self.refresh()

    # -- table ------------------------------------------------------------

    def refresh(self) -> None:
        selected = self.selected_repository()
        repos = self.state.config.repositories
        self.table.setRowCount(len(repos))
        for row, repo in enumerate(repos):
            jobs = self.state.config.jobs_for_repository(repo.id)
            try:
                location = repository_url(repo)
            except KeyError:
                location = "(incomplete)"
            values = [repo.name, backend_spec(repo.backend).label.split(" (")[0], location,
                      str(len(jobs))]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, repo.id)
                self.table.setItem(row, column, item)
            if selected and repo.id == selected.id:
                self.table.selectRow(row)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._update_buttons()

    def selected_repository(self) -> Repository | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        repo_id = self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        try:
            return self.state.config.repository(repo_id)
        except KeyError:
            return None

    def select_repository(self, repository_id: str) -> bool:
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == repository_id:
                self.table.selectRow(row)
                return True
        return False

    def _update_buttons(self) -> None:
        has_selection = self.selected_repository() is not None
        for widget in self._repo_buttons:
            widget.setEnabled(has_selection)

    # -- add / edit / delete ----------------------------------------------

    def add_repository(self) -> None:
        dialog = RepositoryDialog(self.state, None, self)
        if dialog.exec():
            repo = dialog.result_repository()
            if self._store(repo, dialog.result_secrets()) and dialog.should_initialize:
                self.initialize(repo)

    def edit_repository(self) -> None:
        repo = self.selected_repository()
        if not repo:
            return
        dialog = RepositoryDialog(self.state, repo, self)
        if dialog.exec():
            repo = dialog.result_repository()
            if self._store(repo, dialog.result_secrets()) and dialog.should_initialize:
                self.initialize(repo)

    def _store(self, repo: Repository, secrets: dict[str, str]) -> bool:
        try:
            for field, value in secrets.items():
                self.state.secrets.set(repo.id, field, value)
        except SecretError as exc:
            show_error(self, "Keyring error", str(exc))
            return False
        self.state.save_repository(repo)
        return True

    def delete_repository(self) -> None:
        repo = self.selected_repository()
        if not repo:
            return
        if self.state.config.jobs_for_repository(repo.id):
            show_error(self, "Repository in use", "Delete or move the jobs using it first.")
            return
        if not confirm(
            self, "Remove repository",
            f"Remove '{repo.name}' from YABackup?\n\n"
            "The stored backup data is NOT deleted; you can connect to it again later.",
        ):
            return
        spec = backend_spec(repo.backend)
        try:
            for field in ["password", *(f.key for f in spec.secret_fields)]:
                self.state.secrets.delete(repo.id, field)
        except SecretError as exc:
            show_error(self, "Keyring error", str(exc))
        self.state.config.remove_repository(repo.id)
        self.state.save()

    # -- maintenance ------------------------------------------------------

    def _run(self, title: str, work, on_success=None, repo: Repository | None = None) -> None:
        repo = repo or self.selected_repository()
        if not repo:
            return
        try:
            client = self.state.client(repo)
        except RuntimeError as exc:
            show_error(self, title, str(exc))
            return
        self._log(f"▶ {title}: {repo.name}")

        def done(result) -> None:
            text = on_success(result) if on_success else "Done."
            self._log(f"✔ {title}: {text}")

        def failed(message: str) -> None:
            self._log(f"✘ {title} failed: {message}")
            show_error(self, f"{title} failed", message)

        self.state.tasks.start(lambda _task: work(client), on_success=done, on_failure=failed)

    def _log(self, text: str) -> None:
        self.output.appendPlainText(text)

    def initialize(self, repo: Repository | None = None) -> None:
        self._run("Initialize", lambda c: c.init(), lambda _r: "Repository created.",
                  repo=repo)

    def check(self, read_data_subset: str) -> None:
        def summary(result) -> str:
            lines = [ln for ln in result.stdout.splitlines() if ln.strip()]
            return "No errors found." if result.ok else "\n".join(lines[-5:])

        title = "Verify data" if read_data_subset else "Check"
        self._run(title, lambda c: c.check(read_data_subset), summary)

    def statistics(self) -> None:
        def work(client) -> str:
            restore = client.stats("restore-size")
            raw = client.stats("raw-data")
            ratio = raw.get("compression_ratio")
            parts = [
                f"{restore.get('snapshots_count', 0)} snapshots",
                f"{format_bytes(restore.get('total_size'))} of files when restored",
                f"{format_bytes(raw.get('total_size'))} stored",
            ]
            if raw.get("total_uncompressed_size"):
                parts.append(f"{format_bytes(raw['total_uncompressed_size'])} before compression")
            if ratio:
                parts.append(f"compression ratio {float(ratio):.2f}×")
            return ", ".join(parts)

        self._run("Statistics", work, lambda text: text)

    def prune(self) -> None:
        if confirm(self, "Prune", "Remove unreferenced data from the repository now?"):
            self._run("Prune", lambda c: c.prune())

    def unlock(self) -> None:
        if confirm(
            self, "Unlock",
            "Only unlock if no other backup is running against this repository. Continue?",
        ):
            self._run("Unlock", lambda c: c.unlock())
