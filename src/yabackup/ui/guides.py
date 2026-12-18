"""Guides: a browsable page, a pop-up guide window and '?' help buttons."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from yabackup.guides import LEVELS, Guide, all_guides, guide
from yabackup.ui import theme
from yabackup.ui.widgets import Card, PageHeader, hint, page_layout

ALL = "All levels"
LEVEL_MARKS = {"Beginner": "●", "Intermediate": "●●", "Advanced": "●●●", "All levels": "○"}


class GuideBrowser(QWidget):
    """Topic list with search and level filter, plus the guide text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search guides…")
        self.search.setClearButtonEnabled(True)
        self.level = QComboBox()
        self.level.addItem("Any level", None)
        for level in LEVELS[:3]:
            self.level.addItem(level, level)
        self.topics = QListWidget()
        self.topics.setWordWrap(True)
        self.text = QTextBrowser()
        self.text.setOpenLinks(False)
        self.text.anchorClicked.connect(self._link_clicked)
        self.search.textChanged.connect(self._fill)
        self.level.currentIndexChanged.connect(self._fill)
        self.topics.currentItemChanged.connect(self._topic_changed)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.level)
        left_layout.addWidget(self.topics)
        left_layout.addWidget(hint("● beginner  ●● intermediate  ●●● advanced"))

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(self.text)
        splitter.setSizes([340, 700])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)
        self._fill()

    def _fill(self) -> None:
        current = self.current_slug()
        level = self.level.currentData()
        self.topics.blockSignals(True)
        self.topics.clear()
        for item in all_guides():
            if level and item.level not in (level, ALL):
                continue
            if not item.matches(self.search.text()):
                continue
            entry = QListWidgetItem(f"{LEVEL_MARKS[item.level]}  {item.title}")
            entry.setData(Qt.ItemDataRole.UserRole, item.slug)
            entry.setToolTip(item.level)
            self.topics.addItem(entry)
        self.topics.blockSignals(False)
        if not self._select(current) and self.topics.count():
            self.topics.setCurrentRow(0)

    def _select(self, slug: str | None) -> bool:
        for row in range(self.topics.count()):
            if self.topics.item(row).data(Qt.ItemDataRole.UserRole) == slug:
                self.topics.setCurrentRow(row)
                return True
        return False

    def current_slug(self) -> str | None:
        item = self.topics.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _topic_changed(self, item: QListWidgetItem | None) -> None:
        if item:
            self._render(guide(item.data(Qt.ItemDataRole.UserRole)))

    def _render(self, item: Guide) -> None:
        self.text.setMarkdown(f"# {item.title}\n\n*{item.level}*\n\n{item.body}")
        self.text.verticalScrollBar().setValue(0)

    def open(self, slug: str) -> None:
        """Show a guide, clearing filters that would hide it."""
        if not self._select(slug):
            self.search.clear()
            self.level.setCurrentIndex(0)
            self._select(slug)

    def _link_clicked(self, url: QUrl) -> None:
        if url.scheme() == "guide":
            self.open(url.path())
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)


class GuidesPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.browser = GuideBrowser()
        self.header = PageHeader(
            "Guides",
            "Step-by-step help, from your first backup to a ransomware-resistant NAS. "
            "The ? buttons around the app open the guide for that spot.",
        )
        card = Card()
        card.addWidget(self.browser, 1)
        layout = page_layout(self)
        layout.addWidget(self.header)
        layout.addWidget(card, 1)


class GuideWindow(QDialog):
    """A separate, non-modal guide window (usable while a dialog is open)."""

    def __init__(self, slug: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("YABackup guides")
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(900, 620)
        self.browser = GuideBrowser()
        layout = QVBoxLayout(self)
        layout.addWidget(self.browser)
        self.browser.open(slug)


def show_guide(slug: str, parent: QWidget | None = None) -> GuideWindow:
    window = GuideWindow(slug, parent)
    window.show()
    window.raise_()
    return window


def help_button(slug_or_callable, parent: QWidget | None = None,
                tooltip: str = "Open the guide for this") -> QToolButton:
    """A '?' button. Pass a slug, or a callable returning one (context dependent)."""
    button = QToolButton(parent)
    button.setObjectName("HelpButton")
    button.setText("?")
    button.setIcon(theme.icon("circle-question-mark", "muted"))
    button.setIconSize(QSize(18, 18))
    button.setToolTip(tooltip)
    button.setAccessibleName("Help")
    button.setAutoRaise(False)

    def clicked() -> None:
        slug = slug_or_callable() if callable(slug_or_callable) else slug_or_callable
        show_guide(slug, button.window())

    button.clicked.connect(clicked)
    return button


def page_header(title: str, slug: str, subtitle: str = "") -> PageHeader:
    """Page header with a '?' button that opens the guide `slug`."""
    return PageHeader(title, subtitle, guide=slug)
