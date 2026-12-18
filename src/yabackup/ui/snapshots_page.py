"""Snapshots page: list snapshots, browse files, restore, compare, forget."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from yabackup.format import format_bytes, format_time
from yabackup.models import Repository
from yabackup.restic.parser import DiffResult, Node, Snapshot
from yabackup.ui import theme
from yabackup.ui.guides import page_header
from yabackup.ui.progress import ProgressCard
from yabackup.ui.restore_dialog import RestoreDialog
from yabackup.ui.state import AppState
from yabackup.ui.widgets import (
    Card,
    button,
    confirm,
    page_layout,
    show_error,
    style_table,
)

PATH_ROLE = Qt.ItemDataRole.UserRole
LOADED_ROLE = Qt.ItemDataRole.UserRole + 1
PLACEHOLDER = "Loading…"


def short_path(path: str) -> str:
    """Last folder of a backed-up path ('/home/me/Documents' -> 'Documents');
    the full paths are in the tooltip."""
    name = path.rstrip("/\\").replace("\\", "/").rsplit("/", 1)[-1]
    return name or path


class SnapshotsPage(QWidget):
    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.snapshots: list[Snapshot] = []
        self.current_snapshot: Snapshot | None = None
        self.restore_cards: list[ProgressCard] = []
        self._folder_icon = theme.icon("folder", "accent_text")
        self._file_icon = theme.icon("file", "muted")

        self.repository = QComboBox()
        self.repository.currentIndexChanged.connect(self._repository_changed)
        self.job_filter = QComboBox()
        self.job_filter.currentIndexChanged.connect(self.refresh)
        refresh = button("Refresh", "refresh-cw")
        refresh.clicked.connect(self.refresh)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(QLabel("Repository"))
        top.addWidget(self.repository, 1)
        top.addSpacing(8)
        top.addWidget(QLabel("Job"))
        top.addWidget(self.job_filter, 1)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["ID", "Time", "Host", "Paths", "Tags"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        style_table(self.table)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Size", "Modified"])
        header = self.tree.header()
        header.setStretchLastSection(False)
        # Name fills the free space but never shrinks below its content, so deep
        # paths scroll sideways instead of losing their names (see _fit_name_column).
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setIndentation(16)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree.itemExpanded.connect(self._fit_name_column_later)
        self.tree.itemCollapsed.connect(self._fit_name_column_later)
        self.tree.viewport().installEventFilter(self)
        style_table(self.tree)
        self.tree.itemExpanded.connect(self._load_children)
        self.tree.itemChanged.connect(self._propagate_check)
        self.tree_label = QLabel("Select a snapshot to browse its files. "
                                 "Tick files or folders to restore only those.")
        self.tree_label.setWordWrap(True)
        theme.set_role(self.tree_label, "muted")
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.tree_label)
        right_layout.addWidget(self.tree)

        splitter = QSplitter()
        splitter.addWidget(self.table)
        splitter.addWidget(right)
        splitter.setSizes([500, 540])  # favour the file tree a little
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 7)

        self.restore_button = button("Restore…", "rotate-ccw", role="primary")
        self.diff_button = button("Compare two", "git-compare")
        self.forget_button = button("Delete snapshots…", "trash", role="danger")
        self.restore_button.clicked.connect(self.restore)
        self.diff_button.clicked.connect(self.compare)
        self.forget_button.clicked.connect(self.forget)
        self.status = QLabel()
        theme.set_role(self.status, "muted")
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(self.status, 1)
        actions.addWidget(self.diff_button)
        actions.addWidget(self.forget_button)
        actions.addWidget(self.restore_button)

        self.activity = QVBoxLayout()
        self.header = page_header(
            "Snapshots & Restore", "restoring",
            subtitle="Browse your backups and bring files back.",
        )
        self.header.add_action(refresh)
        card = Card()
        card.addLayout(top)
        card.addWidget(splitter, 1)
        card.addLayout(actions)
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(card, 1)
        layout.addLayout(self.activity)

        state.config_changed.connect(self._reload_repositories)
        state.job_finished.connect(lambda _record: self._refresh_if_visible())
        self._reload_repositories()
        self._update_buttons()

    # -- repository / filter ----------------------------------------------

    def _reload_repositories(self) -> None:
        current = self.repository.currentData()
        self.repository.blockSignals(True)
        self.repository.clear()
        for repo in self.state.config.repositories:
            self.repository.addItem(repo.name, repo.id)
        index = self.repository.findData(current)
        self.repository.setCurrentIndex(max(index, 0))
        self.repository.blockSignals(False)
        self._reload_jobs()

    def _repository_changed(self) -> None:
        self._reload_jobs()
        self.refresh()

    def _reload_jobs(self) -> None:
        self.job_filter.blockSignals(True)
        self.job_filter.clear()
        self.job_filter.addItem("All", None)
        repo_id = self.repository.currentData()
        for job in self.state.config.jobs_for_repository(repo_id) if repo_id else []:
            self.job_filter.addItem(job.name, job.job_tag)
        self.job_filter.blockSignals(False)

    def selected_repository(self) -> Repository | None:
        repo_id = self.repository.currentData()
        try:
            return self.state.config.repository(repo_id) if repo_id else None
        except KeyError:
            return None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.snapshots:
            self.refresh()

    def _refresh_if_visible(self) -> None:
        if self.isVisible():
            self.refresh()

    # -- snapshots --------------------------------------------------------

    def refresh(self) -> None:
        repo = self.selected_repository()
        self.table.setRowCount(0)
        self.tree.clear()
        self.snapshots = []
        self.current_snapshot = None
        if not repo:
            self.status.setText("No repository configured.")
            return
        try:
            client = self.state.client(repo)
        except RuntimeError as exc:
            self.status.setText(str(exc))
            return
        tag = self.job_filter.currentData()
        self.status.setText("Loading snapshots…")
        self.state.tasks.start(
            lambda _task: client.snapshots(tag=tag),
            on_success=self._show_snapshots,
            on_failure=lambda message: self.status.setText(f"Could not load: {message}"),
        )

    def _show_snapshots(self, snapshots: list[Snapshot]) -> None:
        self.snapshots = snapshots
        jobs = {job.id: job.name for job in self.state.config.jobs}
        self.table.setRowCount(len(snapshots))
        for row, snapshot in enumerate(snapshots):
            tags = list(snapshot.user_tags)
            if snapshot.job_id in jobs:
                tags.insert(0, jobs[snapshot.job_id])  # the job name is its tag
            values = [
                snapshot.short_id, format_time(snapshot.time), snapshot.hostname,
                ", ".join(short_path(path) for path in snapshot.paths), ", ".join(tags),
            ]
            tips = ["", "", snapshot.hostname, "\n".join(snapshot.paths), "\n".join(tags)]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(PATH_ROLE, row)
                item.setToolTip(tips[column] or "\n".join(snapshot.paths))
                self.table.setItem(row, column, item)
        self._size_snapshot_columns()
        self.status.setText(f"{len(snapshots)} snapshot(s)")
        self._update_buttons()

    def _size_snapshot_columns(self) -> None:
        """ID and time fit; host and tags get a capped width; paths take the rest.

        Host is hidden while every snapshot comes from one computer.
        """
        header = self.table.horizontalHeader()
        self.table.resizeColumnsToContents()
        hosts = {snapshot.hostname for snapshot in self.snapshots}
        self.table.setColumnHidden(2, len(hosts) <= 1)
        for column, cap in ((2, 140), (4, 100)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(column, min(self.table.columnWidth(column), cap))
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(60)

    def selected_snapshots(self) -> list[Snapshot]:
        model = self.table.selectionModel()
        rows = sorted({index.row() for index in model.selectedRows()}) if model else []
        return [self.snapshots[row] for row in rows if row < len(self.snapshots)]

    def _selection_changed(self) -> None:
        selected = self.selected_snapshots()
        self._update_buttons()
        snapshot = selected[0] if len(selected) == 1 else None
        if snapshot is self.current_snapshot:
            return
        self.current_snapshot = snapshot
        self.tree.clear()
        if snapshot:
            root = self._add_node(self.tree.invisibleRootItem(), "/", "/", True)
            root.setExpanded(True)

    def _update_buttons(self) -> None:
        count = len(self.selected_snapshots())
        self.restore_button.setEnabled(count == 1)
        self.diff_button.setEnabled(count == 2)
        self.forget_button.setEnabled(count >= 1)

    # -- file tree --------------------------------------------------------

    def _add_node(self, parent: QTreeWidgetItem, name: str, path: str, is_dir: bool,
                  node: Node | None = None) -> QTreeWidgetItem:
        item = QTreeWidgetItem([name])
        item.setData(0, PATH_ROLE, path)
        item.setToolTip(0, path)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.Unchecked)
        item.setIcon(0, self._folder_icon if is_dir else self._file_icon)
        if node and not is_dir:
            item.setText(1, format_bytes(node.size))
        if node and node.mtime:
            item.setText(2, format_time(node.mtime))
        if is_dir:
            item.addChild(QTreeWidgetItem([PLACEHOLDER]))
        parent.addChild(item)
        return item

    def _propagate_check(self, item: QTreeWidgetItem, column: int) -> None:
        """Ticking a folder ticks everything loaded below it (and vice versa)."""
        if column != 0 or not item.data(0, PATH_ROLE):
            return
        state = item.checkState(0)
        self.tree.blockSignals(True)
        stack = [item.child(i) for i in range(item.childCount())]
        while stack:
            child = stack.pop()
            if child.data(0, PATH_ROLE):
                child.setCheckState(0, state)
                stack.extend(child.child(i) for i in range(child.childCount()))
        self.tree.blockSignals(False)
        self.tree.viewport().update()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.tree.viewport() and event.type() == QEvent.Type.Resize:
            self._fit_name_column_later()
        return super().eventFilter(watched, event)

    def _fit_name_column_later(self, *_args) -> None:
        QTimer.singleShot(0, self._fit_name_column)

    def _fit_name_column(self) -> None:
        """Give Name all free width, but at least what its visible rows need."""
        if not isValid(self.tree):
            return
        others = self.tree.columnWidth(1) + self.tree.columnWidth(2)
        free = self.tree.viewport().width() - others
        self.tree.setColumnWidth(0, max(self._name_width_needed(), free, 160))

    def _name_width_needed(self) -> int:
        """Width of the widest shown name, indentation included (all rows, not
        only those in view, so scrolling down never reveals cut-off names)."""
        indent = self.tree.indentation()
        widest = 0
        stack = [(self.tree.topLevelItem(i), 1) for i in range(self.tree.topLevelItemCount())]
        while stack and len(stack) < 5000:
            item, depth = stack.pop()
            index = self.tree.indexFromItem(item, 0)
            widest = max(widest, depth * indent + self.tree.sizeHintForIndex(index).width())
            if item.isExpanded():
                stack.extend((item.child(i), depth + 1) for i in range(item.childCount()))
        return widest + 4

    def _load_children(self, item: QTreeWidgetItem) -> None:
        if item.data(0, LOADED_ROLE) or not self.current_snapshot:
            return
        item.setData(0, LOADED_ROLE, True)
        repo = self.selected_repository()
        snapshot = self.current_snapshot
        path = item.data(0, PATH_ROLE)
        try:
            client = self.state.client(repo)
        except RuntimeError as exc:
            show_error(self, "Browse", str(exc))
            return

        def show(nodes: list[Node]) -> None:
            if snapshot is not self.current_snapshot or not isValid(item):
                return  # user moved on, or the tree was rebuilt
            item.takeChildren()
            checked = item.checkState(0)
            for node in nodes:
                child = self._add_node(item, node.name, node.path, node.is_dir, node)
                child.setCheckState(0, checked)
            if not nodes:
                item.addChild(QTreeWidgetItem(["(empty)"]))
            elif len(nodes) == 1 and nodes[0].is_dir:
                item.child(0).setExpanded(True)  # walk down long single-folder chains
            self._fit_name_column_later()

        def failed(message: str) -> None:
            if not isValid(item):
                return
            item.setData(0, LOADED_ROLE, False)
            item.takeChildren()
            item.addChild(QTreeWidgetItem([PLACEHOLDER]))
            item.setExpanded(False)
            show_error(self, "Could not list folder", message)

        self.state.tasks.start(
            lambda _task: client.list_directory(snapshot.id, path),
            on_success=show, on_failure=failed,
        )

    def checked_paths(self) -> list[str]:
        """Top-most checked paths (children of a checked folder are implied)."""
        paths: list[str] = []

        def walk(item: QTreeWidgetItem) -> None:
            for index in range(item.childCount()):
                child = item.child(index)
                path = child.data(0, PATH_ROLE)
                if path and child.checkState(0) == Qt.CheckState.Checked:
                    paths.append(path)
                elif path:
                    walk(child)

        walk(self.tree.invisibleRootItem())
        return [] if paths == ["/"] else paths

    # -- actions ----------------------------------------------------------

    def restore(self) -> None:
        selected = self.selected_snapshots()
        repo = self.selected_repository()
        if len(selected) != 1 or not repo:
            return
        dialog = RestoreDialog(selected[0], self.checked_paths(), self)
        if not dialog.exec():
            return
        request = dialog.request()
        try:
            client = self.state.client(repo)
        except RuntimeError as exc:
            show_error(self, "Restore", str(exc))
            return

        def work(task):
            return client.restore(request, on_event=task.emit_event, cancel=task.cancel_token)

        task = self.state.tasks.start(work, important=not request.dry_run)
        title = "Dry run" if request.dry_run else "Restoring"
        card = ProgressCard(f"{title} {selected[0].short_id} → {request.target}", task)
        task.signals.succeeded.connect(lambda _r: card.finish("✔ Restore finished"))
        if not request.dry_run:
            task.signals.succeeded.connect(lambda _r: self._restore_tested())
        task.signals.failed.connect(lambda msg: self._restore_failed(card, msg))
        card.closed.connect(card.deleteLater)
        self.activity.addWidget(card)

    def _restore_tested(self) -> None:
        """Remember that a restore has worked once (ticks the Overview's last setup step)."""
        settings = self.state.config.settings
        if not settings.restore_tested:
            settings.restore_tested = True
            self.state.save()

    def _restore_failed(self, card: ProgressCard, message: str) -> None:
        cancelled = message.strip() == "Cancelled."
        card.finish("Cancelled" if cancelled else "✘ Restore failed")
        if not cancelled:
            show_error(self, "Restore failed", message)

    def compare(self) -> None:
        selected = self.selected_snapshots()
        repo = self.selected_repository()
        if len(selected) != 2 or not repo:
            return
        older, newer = sorted(selected, key=lambda s: s.time)
        client = self.state.client(repo)
        self.status.setText("Comparing…")
        self.state.tasks.start(
            lambda _task: client.diff(older.id, newer.id),
            on_success=lambda diff: self._show_diff(older, newer, diff),
            on_failure=lambda message: show_error(self, "Compare failed", message),
        )

    def _show_diff(self, older: Snapshot, newer: Snapshot, diff: DiffResult) -> None:
        self.status.setText(f"{len(self.snapshots)} snapshot(s)")
        labels = {"+": "added", "-": "removed", "M": "modified", "T": "type changed",
                  "U": "metadata changed", "?": "changed"}
        lines = [f"{modifier}  {path}" for modifier, path in diff.changes]
        stats = diff.statistics
        added, removed = stats.get("added", {}), stats.get("removed", {})
        header = (
            f"{older.short_id} ({format_time(older.time)}) → "
            f"{newer.short_id} ({format_time(newer.time)})\n"
            f"Files: +{added.get('files', 0)} −{removed.get('files', 0)}, "
            f"changed {stats.get('changed_files', 0)}.  "
            f"Data: +{format_bytes(added.get('bytes'))} −{format_bytes(removed.get('bytes'))}\n"
            "Legend: " + ", ".join(f"{k} {v}" for k, v in labels.items()) + "\n"
        )
        dialog = QDialog(self)
        dialog.setWindowTitle("Snapshot differences")
        dialog.resize(760, 520)
        text = QPlainTextEdit(header + "\n" + ("\n".join(lines) or "No file changes."))
        text.setReadOnly(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(text)
        layout.addWidget(buttons)
        dialog.exec()

    def forget(self) -> None:
        selected = self.selected_snapshots()
        repo = self.selected_repository()
        if not selected or not repo:
            return
        ids = ", ".join(s.short_id for s in selected)
        if not confirm(
            self, "Delete snapshots",
            f"Permanently delete {len(selected)} snapshot(s) ({ids}) and prune "
            "the data only they used?\n\nThis cannot be undone.",
        ):
            return
        client = self.state.client(repo)
        self.status.setText("Deleting…")
        self.state.tasks.start(
            lambda _task: client.forget_snapshots([s.id for s in selected], prune=True),
            on_success=lambda _r: self.refresh(),
            on_failure=lambda message: show_error(self, "Delete failed", message),
        )
