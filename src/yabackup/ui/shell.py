"""Window chrome: the navigation sidebar and the status line above the pages."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from yabackup import APP_NAME, __version__
from yabackup.restic.installer import ResticStatus, parse_version
from yabackup.ui import theme

EXPANDED_WIDTH = 232
COLLAPSED_WIDTH = 68


class Sidebar(QFrame):
    """Navigation: app name, one button per page, collapse toggle, versions.

    Mirrors the bits of QListWidget the window uses (count, currentRow,
    setCurrentRow, currentRowChanged), so row n is page n of the stack.
    """

    currentRowChanged = Signal(int)
    collapsed_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAccessibleName("Navigation")
        self.buttons: list[QToolButton] = []
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.group.idToggled.connect(self._toggled)
        self._collapsed = False

        self.title = QLabel(APP_NAME)
        self.title.setObjectName("SidebarTitle")
        self.subtitle = QLabel("Backups with restic")
        theme.set_role(self.subtitle, "muted")
        self.collapse_button = QToolButton()
        self.collapse_button.setObjectName("CollapseButton")
        self.collapse_button.setIconSize(QSize(18, 18))
        self.collapse_button.clicked.connect(lambda: self.set_collapsed(not self._collapsed))

        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        self.brand = QWidget()
        brand_layout = QHBoxLayout(self.brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.addLayout(names, 1)
        self.top = QHBoxLayout()
        self.top.setContentsMargins(6, 0, 0, 0)
        self.top.addWidget(self.brand, 1)
        self.top.addWidget(self.collapse_button, 0, Qt.AlignmentFlag.AlignTop)

        self.nav = QVBoxLayout()
        self.nav.setSpacing(4)

        self.app_version = QLabel(f"{APP_NAME} {__version__}")
        self.restic_version = QLabel("restic: checking…")
        for label in (self.app_version, self.restic_version):
            theme.set_role(label, "muted")
        self.footer = QWidget()
        footer_layout = QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(8, 0, 0, 0)
        footer_layout.setSpacing(2)
        footer_layout.addWidget(self.app_version)
        footer_layout.addWidget(self.restic_version)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 20, 14, 16)
        layout.setSpacing(0)
        layout.addLayout(self.top)
        layout.addSpacing(26)
        layout.addLayout(self.nav)
        layout.addStretch(1)
        layout.addWidget(self.footer)
        self._apply_collapsed()

    # -- pages ------------------------------------------------------------

    def add_page(self, label: str, page_icon: QIcon) -> QToolButton:
        button = QToolButton()
        button.setObjectName("NavButton")
        button.setCheckable(True)
        # Spaces separate icon and label; '&' would otherwise become a mnemonic.
        button.setText("  " + label.replace("&", "&&"))
        button.setIcon(page_icon)
        button.setIconSize(QSize(20, 20))
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.group.addButton(button, len(self.buttons))
        self.buttons.append(button)
        self.nav.addWidget(button)
        self._style_button(button)
        return button

    def count(self) -> int:
        return len(self.buttons)

    def currentRow(self) -> int:
        return self.group.checkedId()

    def setCurrentRow(self, row: int) -> None:
        if 0 <= row < len(self.buttons):
            had_focus = any(button.hasFocus() for button in self.buttons)
            self.buttons[row].setChecked(True)
            if had_focus:  # keep the focus ring on the active page
                self.buttons[row].setFocus()

    def _toggled(self, row: int, checked: bool) -> None:
        if checked:
            self.currentRowChanged.emit(row)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Up/Down move between pages, like the list it replaces."""
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(event.key())
        if step and self.buttons:
            row = (max(self.currentRow(), 0) + step) % len(self.buttons)
            self.setCurrentRow(row)
            self.buttons[row].setFocus()
            return
        super().keyPressEvent(event)

    # -- collapse ---------------------------------------------------------

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed == self._collapsed:
            return
        self._collapsed = collapsed
        self._apply_collapsed()
        self.collapsed_changed.emit(collapsed)

    def _apply_collapsed(self) -> None:
        collapsed = self._collapsed
        self.setFixedWidth(COLLAPSED_WIDTH if collapsed else EXPANDED_WIDTH)
        self.brand.setVisible(not collapsed)
        self.footer.setVisible(not collapsed)
        self.collapse_button.setIcon(theme.icon(
            "panel-left-open" if collapsed else "panel-left-close", "sidebar_text"
        ))
        text = "Expand sidebar" if collapsed else "Collapse sidebar"
        self.collapse_button.setToolTip(text)
        self.collapse_button.setAccessibleName(text)
        self.top.setAlignment(self.collapse_button,
                              Qt.AlignmentFlag.AlignHCenter if collapsed
                              else Qt.AlignmentFlag.AlignTop)
        self.top.setContentsMargins(0 if collapsed else 6, 0, 0, 0)
        for button in self.buttons:
            self._style_button(button)

    def _style_button(self, button: QToolButton) -> None:
        button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly if self._collapsed
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )

    # -- versions ---------------------------------------------------------

    def show_restic(self, status: ResticStatus) -> None:
        if status.ok:
            parsed = parse_version(status.version)
            version = ".".join(map(str, parsed)) if parsed else status.version
            self.restic_version.setText(f"restic {version}")
            self.restic_version.setToolTip(status.path)
        else:
            self.restic_version.setText("restic not found")
            self.restic_version.setToolTip(status.problem)


def format_ago(when: datetime, now: datetime | None = None) -> str:
    """'just now', '5 min ago', '2 h ago', '3 days ago'."""
    now = now or datetime.now(when.tzinfo)
    seconds = max((now - when).total_seconds(), 0)
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    days = int(seconds // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


class StatusLine(QLabel):
    """'● 2 jobs scheduled · last backup 2 h ago', or '● restic missing'."""

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusLine")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.state = state
        self.restic_ok = True
        self.timer = QTimer(self)
        self.timer.setInterval(60_000)  # keep "x min ago" current
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        state.config_changed.connect(self.refresh)
        state.history_changed.connect(self.refresh)
        state.job_started.connect(self._changed)
        theme.manager().changed.connect(self._changed)

    def _changed(self, *_args) -> None:
        self.refresh()

    def set_restic_ok(self, ok: bool) -> None:
        self.restic_ok = ok
        self.refresh()

    def summary(self) -> tuple[str, str]:
        """(token, text) describing the current state."""
        if not self.restic_ok:
            return "danger", "restic missing"
        running = len(self.state.running_jobs)
        if running:
            return "accent_text", f"{running} backup{'s' if running > 1 else ''} running"
        jobs = self.state.config.jobs
        if not jobs:
            return "muted", "No backup jobs yet"
        scheduled = sum(1 for job in jobs if job.schedule.enabled)
        parts = [f"{scheduled} job{'' if scheduled == 1 else 's'} scheduled"
                 if scheduled else "No jobs scheduled"]
        records = self.state.history.records(limit=50)
        last = next((r for r in records if r.status.value in ("success", "warning")), None)
        token = "success"
        if records and records[0].status.value == "failed":
            token = "danger"
            parts.append("last backup failed")
        elif last:
            parts.append(f"last backup {format_ago(last.started_at)}")
        else:
            token = "warning"
            parts.append("no backup yet")
        return token, " · ".join(parts)

    def refresh(self) -> None:
        token, text = self.summary()
        dot = theme.color(token).name()
        self.setText(f"<span style='color:{dot}'>●</span>&nbsp; {text}")
        self.setAccessibleName(f"Status: {text}")
