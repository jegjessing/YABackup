"""Small reusable widgets and helpers."""

from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def icon(theme_name: str, fallback: QStyle.StandardPixmap) -> QIcon:
    themed = QIcon.fromTheme(theme_name)
    if not themed.isNull():
        return themed
    return QApplication.style().standardIcon(fallback)


def show_error(parent: QWidget | None, title: str, message: str) -> None:
    box = QMessageBox(QMessageBox.Icon.Critical, title, message.split("\n\n")[0], parent=parent)
    if "\n\n" in message:
        box.setDetailedText(message)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    guide = box.addButton("Troubleshooting guide", QMessageBox.ButtonRole.HelpRole)
    box.exec()
    if box.clickedButton() is guide:
        from yabackup.ui.guides import show_guide  # avoids an import cycle

        show_guide("troubleshooting", parent)


def confirm(parent: QWidget | None, title: str, message: str) -> bool:
    answer = QMessageBox.question(
        parent, title, message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


def heading(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.4)
    font.setBold(True)
    label.setFont(font)
    return label


def hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: palette(placeholder-text);")
    return label


class PathEdit(QWidget):
    """Line edit with a browse button."""

    def __init__(self, directory: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.directory = directory
        self.edit = QLineEdit()
        browse = QToolButton()
        browse.setText("…")
        browse.setToolTip("Browse")
        browse.clicked.connect(self._browse)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit)
        layout.addWidget(browse)

    def _browse(self) -> None:
        if self.directory:
            path = QFileDialog.getExistingDirectory(self, "Choose folder", self.text())
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Choose file", self.text())
        if path:
            self.edit.setText(path)

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, text: str) -> None:
        self.edit.setText(text)

    def setPlaceholderText(self, text: str) -> None:
        self.edit.setPlaceholderText(text)


class PathListEditor(QWidget):
    """Editable list of filesystem paths (backup sources)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setAcceptDrops(True)
        add_folder = QPushButton("Add folder…")
        add_file = QPushButton("Add file…")
        remove = QPushButton("Remove")
        add_folder.clicked.connect(self._add_folder)
        add_file.clicked.connect(self._add_files)
        remove.clicked.connect(self._remove)
        buttons = QVBoxLayout()
        for button in (add_folder, add_file, remove):
            buttons.addWidget(button)
        buttons.addStretch()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list, 1)
        layout.addLayout(buttons)

    def paths(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_paths(self, paths: list[str]) -> None:
        self.list.clear()
        for path in paths:
            self.add_path(path)

    def add_path(self, path: str) -> None:
        if path and path not in self.paths():
            self.list.addItem(path)

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add folder to back up")
        self.add_path(path)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files to back up")
        for path in paths:
            self.add_path(path)

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
