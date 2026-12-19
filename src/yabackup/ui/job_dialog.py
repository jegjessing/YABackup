"""Create / edit a backup job: sources, exclusions, retention, schedule."""

from __future__ import annotations

import copy
from datetime import datetime

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from yabackup import selection
from yabackup.models import (
    HOUR_INTERVALS,
    MAX_DAY_OF_MONTH,
    WEEKDAY_NAMES,
    BackupJob,
    Frequency,
    RetentionPolicy,
    Schedule,
)
from yabackup.scheduler import SchedulerError, calendar, validate_calendar
from yabackup.ui import theme
from yabackup.ui.dry_run_dialog import DryRunDialog
from yabackup.ui.guides import help_button
from yabackup.ui.retention_preview import RetentionPreviewDialog
from yabackup.ui.state import AppState
from yabackup.ui.source_tree import SourceTree, list_children
from yabackup.ui.widgets import hint

DEFAULT_EXCLUDES = [
    "**/.cache",
    "**/node_modules",
    "**/__pycache__",
    "**/.Trash-*",
    "*.tmp",
    "*.swp",
]
FREQUENCY_LABELS = {
    Frequency.HOURLY: "Every hour",
    Frequency.EVERY_N_HOURS: "Every few hours",
    Frequency.DAILY: "Daily",
    Frequency.WEEKLY: "Weekly",
    Frequency.MONTHLY: "Monthly",
    Frequency.CUSTOM: "Custom (systemd OnCalendar)",
}
TAB_GUIDES = ["getting-started", "exclusions", "retention", "scheduling"]


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


class JobDialog(QDialog):
    def __init__(
        self, state: AppState, job: BackupJob | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.is_new = job is None
        default_repo = state.config.repositories[0].id if state.config.repositories else ""
        self.job = copy.deepcopy(job) if job else BackupJob(
            name="", repository_id=default_repo, excludes=list(DEFAULT_EXCLUDES)
        )
        self.setWindowTitle("New backup job" if self.is_new else f"Edit job – {self.job.name}")
        self.resize(680, 560)

        tabs = QTabWidget()
        self.tabs = tabs
        tabs.addTab(self._general_tab(), "What")
        tabs.addTab(self._exclusions_tab(), "Exclusions")
        tabs.addTab(self._retention_tab(), "Retention")
        tabs.addTab(self._schedule_tab(), "Schedule")
        # The tree's ticks and the exclude patterns show the same thing.
        self.sources.toggled.connect(self._source_toggled)
        self.excludes.textChanged.connect(self._sync_tree)
        self._sync_tree()

        self.error = QLabel()
        theme.set_role(self.error, "danger")
        self.error.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.addButton(
            help_button(self._guide_slug, tooltip="Help for this tab"),
            QDialogButtonBox.ButtonRole.HelpRole,
        )
        dry_run = buttons.addButton("Dry run…", QDialogButtonBox.ButtonRole.ActionRole)
        dry_run.setToolTip("Show what these settings would back up, without uploading")
        dry_run.clicked.connect(self._dry_run)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

    def _guide_slug(self) -> str:
        return TAB_GUIDES[self.tabs.currentIndex()]

    # -- tabs -------------------------------------------------------------

    def _general_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.name = QLineEdit(self.job.name)
        self.name.setPlaceholderText("e.g. Home folder")
        self.repository = QComboBox()
        for repo in self.state.config.repositories:
            self.repository.addItem(repo.name, repo.id)
        self.repository.setCurrentIndex(max(0, self.repository.findData(self.job.repository_id)))
        self.sources = SourceTree()
        self.sources.set_paths(self.job.sources)
        self.tags = QLineEdit(", ".join(self.job.tags))
        self.tags.setPlaceholderText("optional, comma separated")
        self.check_after = QCheckBox("Check repository integrity after each backup")
        self.check_after.setChecked(self.job.check_after_backup)
        form.addRow("Name", self.name)
        form.addRow("Repository", self.repository)
        form.addRow("Back up", self.sources)
        form.addRow("", hint(
            "Expand a folder and untick anything inside it you don't want backed up. "
            "Unticked items are listed on the Exclusions tab."
        ))
        form.addRow("Tags", self.tags)
        form.addRow("", self.check_after)
        return page

    def _exclusions_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.excludes = QPlainTextEdit("\n".join(self.job.excludes))
        self.exclude_if_present = QLineEdit(", ".join(self.job.exclude_if_present))
        self.exclude_if_present.setPlaceholderText(".nobackup")
        self.exclude_caches = QCheckBox("Skip cache folders (marked with CACHEDIR.TAG)")
        self.exclude_caches.setChecked(self.job.exclude_caches)
        self.one_file_system = QCheckBox("Stay on one file system (don't cross mount points)")
        self.one_file_system.setChecked(self.job.one_file_system)
        self.exclude_larger = QLineEdit(self.job.exclude_larger_than)
        self.exclude_larger.setPlaceholderText("e.g. 2G (empty = no limit)")
        form.addRow(hint(
            "One pattern per line. '*' matches within a folder, '**' across folders. "
            "Example: **/node_modules or /home/me/Downloads. Items you untick on the "
            "What tab are added here as full paths; delete a line to tick it again."
        ))
        form.addRow("Exclude patterns", self.excludes)
        form.addRow("Skip folders containing", self.exclude_if_present)
        form.addRow("Skip files larger than", self.exclude_larger)
        form.addRow("", self.exclude_caches)
        form.addRow("", self.one_file_system)
        return page

    def _source_toggled(self, path: str, backed_up: bool) -> None:
        lines = _lines(self.excludes.toPlainText())
        if backed_up:
            lines = selection.include(path, lines, list_children)
        else:
            lines = selection.skip(path, lines)
        self.excludes.setPlainText("\n".join(lines))  # textChanged updates the tree

    def _sync_tree(self) -> None:
        self.sources.set_skipped(selection.skipped_paths(_lines(self.excludes.toPlainText())))

    def _retention_tab(self) -> QWidget:
        policy = self.job.retention
        page = QWidget()
        layout = QVBoxLayout(page)
        self.retention_enabled = QCheckBox("Automatically remove old snapshots after each backup")
        self.retention_enabled.setChecked(policy.enabled)
        layout.addWidget(self.retention_enabled)
        layout.addWidget(hint(
            "Snapshots matching any rule are kept. Only snapshots made by this job are "
            "affected. 0 disables a rule."
        ))
        box = QGroupBox("Keep")
        grid = QGridLayout(box)
        self.keep_spins: dict[str, QSpinBox] = {}
        rules = [
            ("keep_last", "Last snapshots"), ("keep_hourly", "Hourly"),
            ("keep_daily", "Daily"), ("keep_weekly", "Weekly"),
            ("keep_monthly", "Monthly"), ("keep_yearly", "Yearly"),
        ]
        for index, (attr, label) in enumerate(rules):
            spin = QSpinBox()
            spin.setRange(0, 9999)
            spin.setValue(getattr(policy, attr))
            self.keep_spins[attr] = spin
            grid.addWidget(QLabel(label), index // 2, (index % 2) * 2)
            grid.addWidget(spin, index // 2, (index % 2) * 2 + 1)
        self.keep_within = QLineEdit(policy.keep_within)
        self.keep_within.setPlaceholderText("e.g. 30d, 1y6m (keep everything newer than)")
        grid.addWidget(QLabel("Keep all within"), 3, 0)
        grid.addWidget(self.keep_within, 3, 1, 1, 3)
        layout.addWidget(box)
        self.prune = QCheckBox("Prune unreferenced data afterwards (frees space, takes longer)")
        self.prune.setChecked(policy.prune)
        layout.addWidget(self.prune)
        preview = QPushButton("Preview what would be removed…")
        preview.clicked.connect(self._preview_retention)
        preview.setEnabled(not self.is_new)
        if self.is_new:
            preview.setToolTip("Save the job and run a backup first.")
        row = QHBoxLayout()
        row.addWidget(preview)
        row.addStretch()
        layout.addLayout(row)
        layout.addStretch()
        return page

    def _schedule_tab(self) -> QWidget:
        schedule = self.job.schedule
        scheduler = self.state.scheduler
        page = QWidget()
        form = QFormLayout(page)
        self.schedule_form = form
        self.schedule_enabled = QCheckBox("Run this job automatically")
        self.schedule_enabled.setChecked(schedule.enabled)

        self.frequency = QComboBox()
        for frequency, label in FREQUENCY_LABELS.items():
            if frequency == Frequency.CUSTOM and not (
                scheduler.supports_custom or schedule.frequency == Frequency.CUSTOM
            ):
                continue
            self.frequency.addItem(label, frequency)
        self.frequency.setCurrentIndex(max(0, self.frequency.findData(schedule.frequency)))

        self.time_edit = QTimeEdit(QTime(schedule.hour, schedule.minute))
        self.time_edit.setDisplayFormat("HH:mm")
        self.minute = QSpinBox()
        self.minute.setRange(0, 59)
        self.minute.setValue(schedule.minute)
        self.minute.setSuffix(" min past the hour")
        self.interval = QComboBox()
        for hours in HOUR_INTERVALS:
            self.interval.addItem(f"{hours} hours", hours)
        self.interval.setCurrentIndex(max(0, self.interval.findData(schedule.interval_hours)))
        self.weekdays = QWidget()
        weekday_row = QHBoxLayout(self.weekdays)
        weekday_row.setContentsMargins(0, 0, 0, 0)
        self.weekday_boxes: list[QCheckBox] = []
        for index, name in enumerate(WEEKDAY_NAMES):
            box = QCheckBox(name)
            box.setChecked(index in schedule.weekdays)
            box.toggled.connect(self._update_schedule)
            self.weekday_boxes.append(box)
            weekday_row.addWidget(box)
        weekday_row.addStretch()
        self.day_of_month = QSpinBox()
        self.day_of_month.setRange(1, MAX_DAY_OF_MONTH)
        self.day_of_month.setValue(min(max(schedule.day_of_month, 1), MAX_DAY_OF_MONTH))
        self.day_of_month.setToolTip("1–28, so the job runs in every month")
        self.calendar = QLineEdit(schedule.on_calendar)
        self.calendar.setPlaceholderText("systemd OnCalendar expression, e.g. *-*-* 02:00:00")

        for signal in (self.frequency.currentIndexChanged, self.time_edit.timeChanged,
                       self.minute.valueChanged, self.interval.currentIndexChanged,
                       self.day_of_month.valueChanged, self.calendar.textChanged):
            signal.connect(self._update_schedule)

        self.persistent = QCheckBox("Catch up on missed runs (e.g. computer was off)")
        self.persistent.setChecked(schedule.persistent)
        self.random_delay = QSpinBox()
        self.random_delay.setRange(0, 720)
        self.random_delay.setSuffix(" min")
        self.random_delay.setValue(schedule.randomized_delay_minutes)
        self.random_delay.setToolTip(
            "Start up to this many minutes later, at random, so jobs don't all start "
            "at the same moment."
        )
        self.next_run = QLabel()
        self.next_run.setTextFormat(Qt.TextFormat.PlainText)
        self.next_run.setWordWrap(True)

        form.addRow("", self.schedule_enabled)
        form.addRow("How often", self.frequency)
        form.addRow("Every", self.interval)
        form.addRow("On", self.weekdays)
        form.addRow("Day of month", self.day_of_month)
        form.addRow("At", self.time_edit)
        form.addRow("At", self.minute)
        form.addRow("Expression", self.calendar)
        form.addRow("Next run", self.next_run)
        form.addRow("Random delay up to", self.random_delay)
        form.addRow("", self.persistent)
        if not scheduler.available:
            form.addRow(hint(
                f"The scheduler ({scheduler.backend_name}) was not found: schedules are "
                "saved but not installed."
            ))
        else:
            form.addRow(hint(
                f"Scheduled jobs run as {scheduler.backend_name} while you are logged in, "
                "even when YABackup is closed."
            ))
        self._update_schedule()
        return page

    def _schedule(self) -> Schedule:
        """The schedule as currently entered."""
        frequency = Frequency(self.frequency.currentData())
        if frequency == Frequency.HOURLY:
            time = f"00:{self.minute.value():02d}"
        else:
            time = self.time_edit.time().toString("HH:mm")
        return Schedule(
            enabled=self.schedule_enabled.isChecked(),
            frequency=frequency,
            time=time,
            interval_hours=int(self.interval.currentData()),
            weekdays=[i for i, box in enumerate(self.weekday_boxes) if box.isChecked()],
            day_of_month=self.day_of_month.value(),
            on_calendar=self.calendar.text().strip() if frequency == Frequency.CUSTOM else "",
            persistent=self.persistent.isChecked(),
            randomized_delay_minutes=self.random_delay.value(),
        )

    def _update_schedule(self) -> None:
        frequency = Frequency(self.frequency.currentData())
        visible = {
            self.interval: frequency == Frequency.EVERY_N_HOURS,
            self.weekdays: frequency == Frequency.WEEKLY,
            self.day_of_month: frequency == Frequency.MONTHLY,
            self.time_edit: frequency not in (Frequency.HOURLY, Frequency.CUSTOM),
            self.minute: frequency == Frequency.HOURLY,
            self.calendar: frequency == Frequency.CUSTOM,
        }
        for widget, show in visible.items():
            row, _role = self.schedule_form.getWidgetPosition(widget)
            self.schedule_form.setRowVisible(row, show)
        self.time_edit.setToolTip(
            "The first run of the day; then every interval"
            if frequency == Frequency.EVERY_N_HOURS else ""
        )
        self._validate_schedule()

    def _validate_schedule(self) -> bool:
        schedule = self._schedule()
        problem = calendar.validate(schedule)
        next_run = ""
        if not problem and schedule.frequency == Frequency.CUSTOM:
            try:
                next_run = validate_calendar(schedule.on_calendar)
            except SchedulerError as exc:
                problem = str(exc)
        elif not problem:
            next_run = calendar.format_next(calendar.next_run(schedule, datetime.now()))
        if problem:
            theme.set_role(self.next_run, "danger")
            self.next_run.setText(problem)
            return False
        theme.set_role(self.next_run, None)
        self.next_run.setText(next_run or "–")
        return True

    # -- result -----------------------------------------------------------

    def _retention(self) -> RetentionPolicy:
        values = {attr: spin.value() for attr, spin in self.keep_spins.items()}
        return RetentionPolicy(
            **values,
            keep_within=self.keep_within.text().strip(),
            prune=self.prune.isChecked(),
            enabled=self.retention_enabled.isChecked(),
        )

    def result_job(self) -> BackupJob:
        job = self.job
        job.name = self.name.text().strip()
        job.repository_id = self.repository.currentData() or ""
        job.sources = self.sources.paths()
        job.tags = [t.strip() for t in self.tags.text().split(",") if t.strip()]
        job.check_after_backup = self.check_after.isChecked()
        job.excludes = _lines(self.excludes.toPlainText())
        job.exclude_if_present = [
            t.strip() for t in self.exclude_if_present.text().split(",") if t.strip()
        ]
        job.exclude_caches = self.exclude_caches.isChecked()
        job.one_file_system = self.one_file_system.isChecked()
        job.exclude_larger_than = self.exclude_larger.text().strip()
        job.retention = self._retention()
        job.schedule = self._schedule()
        return job

    def _validate(self) -> str:
        if not self.name.text().strip():
            return "Please give the job a name."
        if not self.repository.currentData():
            return "Add a repository first (Repositories page)."
        if not self.sources.paths():
            return "Add at least one folder or file to back up."
        retention = self._retention()
        if retention.enabled and not retention.has_rules:
            return "Retention is enabled but keeps nothing. Set at least one rule."
        if self.schedule_enabled.isChecked() and not self._validate_schedule():
            return "The schedule is not valid (see the Schedule tab)."
        return ""

    def accept(self) -> None:
        error = self._validate()
        if error:
            self.error.setText(error)
            return
        super().accept()

    def _dry_run(self) -> None:
        error = self._validate()
        if error:
            self.error.setText(error)
            return
        self.error.clear()
        DryRunDialog(self.state, copy.deepcopy(self.result_job()), self).exec()

    def _preview_retention(self) -> None:
        retention = self._retention()
        if not retention.has_rules:
            self.error.setText("Set at least one retention rule to preview.")
            return
        repo = self.state.config.repository(self.repository.currentData())
        RetentionPreviewDialog(self.state, repo, retention, self.job.job_tag, self).exec()
