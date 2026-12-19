"""The job's sources as a tree: expand a folder and untick what to leave out."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from yabackup import selection
from yabackup.ui import theme

PATH_ROLE = Qt.ItemDataRole.UserRole
_PLACEHOLDER = "…"
_QT_STATE = {
    selection.CHECKED: Qt.CheckState.Checked,
    selection.PARTIAL: Qt.CheckState.PartiallyChecked,
    selection.UNCHECKED: Qt.CheckState.Unchecked,
}


def list_children(folder: str) -> list[str]:
    """Full paths of a folder's entries, folders first; [] if it can't be read."""
    try:
        with os.scandir(folder) as entries:
            found = [(not _is_folder(e.path), e.name.lower(), e.path) for e in entries]
    except OSError:
        return []
    return [path for *_key, path in sorted(found)]


def _is_folder(path: str) -> bool:
    # restic stores a link as a link, so it can't be opened to untick what's inside.
    return os.path.isdir(path) and not os.path.islink(path)


class SourceTree(QWidget):
    """Backup sources. Unticking an item asks for it to be skipped.

    toggled(path, backed_up) is emitted when the user ticks or unticks an
    item; the owner updates the exclude patterns and calls set_skipped().
    """

    toggled = Signal(str, bool)
    sources_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.tree.itemExpanded.connect(self._populate)
        self.tree.itemChanged.connect(self._item_changed)
        self._skipped: list[str] = []
        self._updating = False
        self._folder_icon = theme.icon("folder", "accent_text")
        self._file_icon = theme.icon("file", "muted")

        add_folder = QPushButton("Add folder…")
        add_file = QPushButton("Add file…")
        remove = QPushButton("Remove")
        remove.setToolTip("Remove the selected folders or files from the job")
        add_folder.clicked.connect(self._add_folder)
        add_file.clicked.connect(self._add_files)
        remove.clicked.connect(self._remove)
        buttons = QVBoxLayout()
        for button in (add_folder, add_file, remove):
            buttons.addWidget(button)
        buttons.addStretch()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tree, 1)
        layout.addLayout(buttons)

    # -- sources ----------------------------------------------------------

    def paths(self) -> list[str]:
        root = self.tree.invisibleRootItem()
        return [root.child(i).data(0, PATH_ROLE) for i in range(root.childCount())]

    def set_paths(self, paths: list[str]) -> None:
        self.tree.clear()
        for path in paths:
            self.add_path(path)

    def add_path(self, path: str) -> None:
        if not path or path in self.paths():
            return
        item = self._make_item(path, path, checkable=False)
        self.tree.addTopLevelItem(item)
        self._refresh_item(item)
        self.sources_changed.emit()

    def _add_folder(self) -> None:
        self.add_path(QFileDialog.getExistingDirectory(self, "Add folder to back up"))

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files to back up")
        for path in paths:
            self.add_path(path)

    def _remove(self) -> None:
        for item in self.tree.selectedItems():
            if item.parent() is None:
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
        self.sources_changed.emit()

    # -- ticking ----------------------------------------------------------

    def set_skipped(self, skipped: list[str]) -> None:
        """Show these full paths, and everything inside them, as unticked."""
        self._skipped = list(skipped)
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            self._refresh_item(root.child(i))

    def item_for(self, path: str) -> QTreeWidgetItem | None:
        """The loaded item for a path, expanding folders on the way down."""
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            if selection.is_within(path, top.data(0, PATH_ROLE)):
                return self._find_below(top, path)
        return None

    def _find_below(self, item: QTreeWidgetItem, path: str) -> QTreeWidgetItem | None:
        if selection.is_within(item.data(0, PATH_ROLE), path):
            return item
        self._populate(item)
        for i in range(item.childCount()):
            child = item.child(i)
            if selection.is_within(path, child.data(0, PATH_ROLE)):
                return self._find_below(child, path)
        return None

    def _make_item(self, label: str, path: str, checkable: bool) -> QTreeWidgetItem:
        item = QTreeWidgetItem([label])
        item.setData(0, PATH_ROLE, path)
        folder = _is_folder(path)
        item.setIcon(0, self._folder_icon if folder else self._file_icon)
        item.setToolTip(0, path)
        if checkable:
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        if folder:
            item.addChild(QTreeWidgetItem([_PLACEHOLDER]))
        return item

    def _populate(self, item: QTreeWidgetItem) -> None:
        if item.childCount() != 1 or item.child(0).data(0, PATH_ROLE) is not None:
            return
        self._updating = True
        try:
            item.takeChildren()
            for path in list_children(item.data(0, PATH_ROLE)):
                child = self._make_item(os.path.basename(path), path, checkable=True)
                item.addChild(child)
        finally:
            self._updating = False
        for i in range(item.childCount()):
            self._refresh_item(item.child(i))

    def _refresh_item(self, item: QTreeWidgetItem) -> None:
        path = item.data(0, PATH_ROLE)
        if path is None:
            return
        state = selection.state(path, self._skipped)
        self._updating = True
        try:
            if item.parent() is None:
                inside = state != selection.CHECKED
                item.setText(0, f"{path}   (some items left out)" if inside else path)
            else:
                item.setCheckState(0, _QT_STATE[state])
        finally:
            self._updating = False
        for i in range(item.childCount()):
            self._refresh_item(item.child(i))

    def _item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._updating or item.parent() is None:
            return
        path = item.data(0, PATH_ROLE)
        # A partly ticked folder becomes fully ticked when clicked.
        backed_up = item.checkState(0) != Qt.CheckState.Unchecked
        self.toggled.emit(path, backed_up)
