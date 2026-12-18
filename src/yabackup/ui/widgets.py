"""Small reusable widgets and helpers."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QStyle,
    QTableView,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from yabackup.ui import theme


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
    theme.set_role(label, "muted")
    return label


def button(text: str, icon_name: str | None = None, role: str | None = None,
           tooltip: str = "") -> QPushButton:
    """A push button with an optional themed icon and role (primary, danger)."""
    widget = QPushButton(text)
    if role:
        theme.set_role(widget, role)
    if icon_name:
        colour = {"primary": "on_accent", "danger": "danger"}.get(role or "", "text")
        widget.setIcon(theme.icon(icon_name, colour))
        widget.setIconSize(QSize(16, 16))
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


class PageHeader(QWidget):
    """Large page title, a friendly one-line subtitle and an optional '?' guide button."""

    def __init__(self, title: str, subtitle: str = "", guide: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PageHeader")
        self.title = QLabel(title)
        theme.set_role(self.title, "title")
        self.title.setAccessibleName(title)
        self.subtitle = QLabel(subtitle)
        self.subtitle.setWordWrap(True)
        theme.set_role(self.subtitle, "muted")
        self.subtitle.setVisible(bool(subtitle))
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self.help = None
        if guide:
            from yabackup.ui.guides import help_button  # avoids an import cycle

            self.help = help_button(guide, tooltip="Open the guide for this page")
            self.actions.addWidget(self.help)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 4)
        row.addLayout(text, 1)
        row.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> None:
        """Add a widget to the right of the title, before the '?' button."""
        self.actions.insertWidget(max(self.actions.count() - (1 if self.help else 0), 0), widget)


class Card(QFrame):
    """A rounded surface with a border and padding, and an optional title."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 18)
        self.body.setSpacing(12)
        self.title = None
        if title:
            self.title = QLabel(title)
            theme.set_role(self.title, "cardtitle")
            self.body.addWidget(self.title)

    def addWidget(self, widget: QWidget, stretch: int = 0) -> None:
        self.body.addWidget(widget, stretch)

    def addLayout(self, layout: QLayout, stretch: int = 0) -> None:
        self.body.addLayout(layout, stretch)


def page_layout(page: QWidget) -> QVBoxLayout:
    """The standard layout of a page: no outer margin (the window adds it)."""
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(16)
    return layout


def style_table(view: QAbstractItemView, row_height: int = 36) -> None:
    """Roomy rows, no grid, hover highlight and a muted small-caps header."""
    view.setAlternatingRowColors(False)
    view.setMouseTracking(True)  # hover highlight
    view.setFrameShape(QFrame.Shape.NoFrame)
    header: QHeaderView | None = None
    if isinstance(view, QTableView):
        view.setShowGrid(False)
        view.setWordWrap(False)  # one line per row; long paths are elided
        view.verticalHeader().setDefaultSectionSize(row_height)
        view.verticalHeader().hide()
        header = view.horizontalHeader()
    elif isinstance(view, QTreeView):
        view.setUniformRowHeights(True)
        header = view.header()
    if header is not None:
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        font = QFont(header.font())
        font.setCapitalization(QFont.Capitalization.AllUppercase)
        font.setPointSizeF(max(font.pointSizeF() * 0.85, 8))
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)
        header.setFont(font)
        model = view.model()
        if model is not None:  # item-based views may carry their own header font
            for section in range(model.columnCount()):
                model.setHeaderData(section, Qt.Orientation.Horizontal, font,
                                    Qt.ItemDataRole.FontRole)
                model.setHeaderData(
                    section, Qt.Orientation.Horizontal,
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                    Qt.ItemDataRole.TextAlignmentRole,
                )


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
