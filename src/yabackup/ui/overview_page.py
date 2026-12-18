"""Overview page: are the files safe? Tinted stat cards, job health, getting started."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from yabackup.history import RunRecord
from yabackup.overview import (
    TONE_TOKEN,
    JobHealth,
    SetupStep,
    StatCard,
    all_job_health,
    setup_steps,
    stat_cards,
)
from yabackup.ui import theme
from yabackup.ui.state import AppState
from yabackup.ui.widgets import Card, PageHeader, button

ICON = QSize(16, 16)


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())


def _icon_label(name: str, token: str, size: int = 16) -> QLabel:
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(theme.icon(name, token).pixmap(QSize(size, size)))
    return label


class StatCardWidget(QFrame):
    """A flat card with a tinted background: small label, big value, one detail line."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.data: StatCard | None = None
        self.icon = QLabel()
        self.icon.setFixedSize(ICON)
        self.title = QLabel()
        theme.set_role(self.title, "tintlabel")
        self.value = QLabel()
        theme.set_role(self.value, "statvalue")
        self.detail = QLabel()
        theme.set_role(self.detail, "muted")
        self.detail.setWordWrap(True)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self.icon)
        head.addWidget(self.title, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)
        layout.addLayout(head)
        layout.addSpacing(4)
        layout.addWidget(self.value)
        layout.addWidget(self.detail)
        layout.addStretch()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(170)

    def show_card(self, card: StatCard) -> None:
        self.data = card
        theme.set_tint(self, card.tint)
        self.icon.setPixmap(theme.icon(card.icon, f"{card.tint}_text").pixmap(ICON))
        self.title.setText(card.title)
        self.value.setText(card.value)
        self.detail.setText(card.detail)
        self.setToolTip(card.tooltip)
        self.setAccessibleName(f"{card.title}: {card.value}. {card.detail}")


class HealthRow(QWidget):
    open_run = Signal(object)  # RunRecord

    def __init__(self, health: JobHealth, running: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.health = health
        token = "accent_text" if running else TONE_TOKEN[health.tone]
        self.dot = QLabel("●")
        self.dot.setStyleSheet(f"color: {theme.color(token).name()};")
        self.dot.setFixedWidth(14)
        self.name = QLabel(health.job.name)
        font = self.name.font()
        font.setWeight(font.Weight.DemiBold)
        self.name.setFont(font)
        self.result = QLabel("Backing up now…" if running else health.result)
        theme.set_role(self.result, "muted" if running else TONE_TOKEN[health.tone])
        self.reason = QLabel(health.reason)
        self.reason.setWordWrap(True)
        theme.set_role(self.reason, "muted")
        self.reason.setVisible(bool(health.reason) and not running)
        text = QVBoxLayout()
        text.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.dot)
        top.addWidget(self.name)
        top.addWidget(self.result)
        top.addStretch()
        text.addLayout(top)
        reason_row = QHBoxLayout()
        reason_row.setSpacing(10)
        reason_row.addSpacing(14)
        reason_row.addWidget(self.reason, 1)
        text.addLayout(reason_row)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 6, 0, 6)
        row.setSpacing(10)
        row.addLayout(text, 1)
        self.view = None
        if health.last is not None:
            self.view = button("View run", tooltip="Open this run on the History page")
            self.view.setAccessibleName(f"View last run of {health.job.name}")
            self.view.clicked.connect(lambda: self.open_run.emit(health.last))
            row.addWidget(self.view, 0, Qt.AlignmentFlag.AlignTop)
        self.setAccessibleName(f"{health.job.name}: {self.result.text()}")


class StepRow(QWidget):
    open_page = Signal(str)

    def __init__(self, number: int, step: SetupStep, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.step = step
        if step.done:
            badge = _icon_label("circle-check", "success", 22)
            badge.setToolTip("Done")
        else:
            badge = QLabel(str(number))
            badge.setFixedSize(22, 22)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            theme.set_role(badge, "stepnumber")
        title = QLabel(step.title)
        font = title.font()
        font.setWeight(font.Weight.DemiBold)
        title.setFont(font)
        if step.done:
            theme.set_role(title, "muted")
        text = QLabel(step.text)
        text.setWordWrap(True)
        theme.set_role(text, "muted")
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(title)
        column.addWidget(text)
        self.go = QToolButton()
        self.go.setObjectName("StepButton")
        self.go.setIcon(theme.icon("arrow-right", "accent_text"))
        self.go.setIconSize(ICON)
        self.go.setToolTip(f"{step.title}: open the page")
        self.go.setAccessibleName(step.title)
        self.go.clicked.connect(lambda: self.open_page.emit(step.target))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(12)
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(column, 1)
        row.addWidget(self.go, 0, Qt.AlignmentFlag.AlignVCenter)


def _separator() -> QFrame:
    line = QFrame()
    line.setObjectName("Separator")
    line.setFixedHeight(1)
    return line


class OverviewPage(QWidget):
    navigate = Signal(str)  # page key: repositories, jobs, snapshots, history
    open_run = Signal(object)  # RunRecord to show on the History page
    maintenance_requested = Signal(str, str)  # repository id, read-data subset ("" = check)

    def __init__(self, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.health: list[JobHealth] = []
        self.steps: list[SetupStep] = []
        self._step_rows: list[StepRow] = []
        self._health_rows: list[HealthRow] = []

        self.header = PageHeader("Overview", "Are your files safe? Everything at a glance.")
        self.cards = [StatCardWidget() for _ in range(4)]
        stats_row = QWidget()  # as tall as the tallest card; every card fills it
        stats_row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        stats = QGridLayout(stats_row)
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(14)
        for column, card in enumerate(self.cards):
            stats.addWidget(card, 0, column)
            stats.setColumnStretch(column, 1)

        # -- get started
        self.setup_card = Card()
        title_row = QHBoxLayout()
        setup_title = QLabel("Get started")
        theme.set_role(setup_title, "cardtitle")
        self.setup_progress = QLabel()
        theme.set_role(self.setup_progress, "muted")
        self.hide_setup = button("Hide", tooltip="Hide this card; the steps stay in the Guides")
        self.hide_setup.setFlat(True)
        self.hide_setup.clicked.connect(self._hide_setup)
        title_row.addWidget(setup_title)
        title_row.addWidget(self.setup_progress)
        title_row.addStretch()
        title_row.addWidget(self.hide_setup)
        self.setup_card.addLayout(title_row)
        self.steps_box = QVBoxLayout()
        self.steps_box.setSpacing(0)
        self.setup_card.addLayout(self.steps_box)
        self.setup_card.body.addStretch()

        # -- health
        self.health_card = Card("Health")
        self.health_box = QVBoxLayout()
        self.health_box.setSpacing(0)
        self.health_card.addLayout(self.health_box)
        self.health_separator = _separator()
        self.health_card.addWidget(self.health_separator)
        maintenance = QHBoxLayout()
        maintenance.setSpacing(8)
        self.repo_label = QLabel("Repository")
        theme.set_role(self.repo_label, "muted")
        self.repo_choice = QComboBox()
        self.repo_choice.setAccessibleName("Repository to check")
        self.check_button = button("Check integrity", "shield-check",
                                   tooltip="Check the repository structure for errors")
        self.verify_button = button("Verify data (10%)", "circle-check",
                                    tooltip="Download and verify a random 10% of the stored data")
        self.check_button.clicked.connect(lambda: self._maintenance(""))
        self.verify_button.clicked.connect(lambda: self._maintenance("10%"))
        maintenance.addWidget(self.repo_label)
        maintenance.addWidget(self.repo_choice)
        maintenance.addStretch()
        maintenance.addWidget(self.check_button)
        maintenance.addWidget(self.verify_button)
        self.maintenance_row = QWidget()
        self.maintenance_row.setLayout(maintenance)
        maintenance.setContentsMargins(0, 0, 0, 0)
        self.health_card.addWidget(self.maintenance_row)
        self.health_card.body.addStretch()

        lower = QHBoxLayout()
        lower.setSpacing(14)
        lower.addWidget(self.setup_card, 5)
        lower.addWidget(self.health_card, 6)

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 4, 0)
        column.setSpacing(16)
        column.addWidget(self.header)
        column.addWidget(stats_row)
        column.addLayout(lower)
        column.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)

        self.timer = QTimer(self)
        self.timer.setInterval(60_000)  # keep "2 h ago" current
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        state.config_changed.connect(self.refresh)
        state.history_changed.connect(self.refresh)
        state.job_started.connect(self._changed)
        state.job_finished.connect(self._changed)
        theme.manager().changed.connect(self._changed)
        self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()  # pick up runs made by scheduled timers

    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def _changed(self, *_args) -> None:
        self.refresh()

    # -- refresh ----------------------------------------------------------

    def refresh(self) -> None:
        config = self.state.config
        now = datetime.now().astimezone()
        self.health = all_job_health(config, self.state.history.records(limit=2000), now)
        for widget, card in zip(self.cards, stat_cards(config, self.health, now), strict=True):
            widget.show_card(card)
        self._fill_health()
        self._fill_setup()

    def _fill_health(self) -> None:
        _clear(self.health_box)
        self._health_rows = []
        if not self.health:
            empty = QLabel("No backup jobs yet. Once a job has run, its result shows here.")
            empty.setWordWrap(True)
            theme.set_role(empty, "muted")
            self.health_box.addWidget(empty)
        for index, health in enumerate(self.health):
            if index:
                self.health_box.addWidget(_separator())
            row = HealthRow(health, health.job.id in self.state.running_jobs)
            row.open_run.connect(self.open_run)
            self._health_rows.append(row)
            self.health_box.addWidget(row)
        repos = self.state.config.repositories
        current = self.repo_choice.currentData()
        self.repo_choice.blockSignals(True)
        self.repo_choice.clear()
        for repo in repos:
            self.repo_choice.addItem(repo.name, repo.id)
        index = self.repo_choice.findData(current)
        self.repo_choice.setCurrentIndex(max(index, 0))
        self.repo_choice.blockSignals(False)
        self.maintenance_row.setVisible(bool(repos))
        self.health_separator.setVisible(bool(repos) and bool(self.health))
        self.repo_choice.setVisible(len(repos) > 1)
        self.repo_label.setText("Repository" if len(repos) > 1 else
                                f"Repository: {repos[0].name}" if repos else "")

    def _fill_setup(self) -> None:
        settings = self.state.config.settings
        self.steps = setup_steps(self.state.config, self.health)
        done = sum(step.done for step in self.steps)
        complete = done == len(self.steps)
        self.setup_card.setVisible(not complete and not settings.setup_hidden)
        self.setup_progress.setText(f"{done} of {len(self.steps)} done")
        _clear(self.steps_box)
        self._step_rows = []
        for number, step in enumerate(self.steps, start=1):
            if number > 1:
                self.steps_box.addWidget(_separator())
            row = StepRow(number, step)
            row.open_page.connect(self.navigate)
            self._step_rows.append(row)
            self.steps_box.addWidget(row)

    # -- actions ----------------------------------------------------------

    def step_rows(self) -> list[StepRow]:
        return list(self._step_rows)

    def health_rows(self) -> list[HealthRow]:
        return list(self._health_rows)

    def _hide_setup(self) -> None:
        self.state.config.settings.setup_hidden = True
        self.state.save()

    def _maintenance(self, subset: str) -> None:
        repo_id = self.repo_choice.currentData()
        if repo_id:
            self.maintenance_requested.emit(repo_id, subset)

    def record_for(self, job_id: str) -> RunRecord | None:
        return next((h.last for h in self.health if h.job.id == job_id), None)
