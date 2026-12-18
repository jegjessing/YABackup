"""Create / edit a backup job: sources, exclusions, retention, schedule."""

from __future__ import annotations

import copy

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
    QVBoxLayout,
    QWidget,
)

from yabackup.models import BackupJob, RetentionPolicy, Schedule
from yabackup.scheduler import CALENDAR_PRESETS, SchedulerError, validate_calendar
from yabackup.ui import theme
from yabackup.ui.dry_run_dialog import DryRunDialog
from yabackup.ui.guides import help_button
from yabackup.ui.retention_preview import RetentionPreviewDialog
from yabackup.ui.state import AppState
from yabackup.ui.widgets import PathListEditor, hint

DEFAULT_EXCLUDES = [
    "**/.cache",
    "**/node_modules",
    "**/__pycache__",
    "**/.Trash-*",
    "*.tmp",
    "*.swp",
]
CUSTOM_PRESET = "Custom…"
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
        self.sources = PathListEditor()
        self.sources.set_paths(self.job.sources)
        self.tags = QLineEdit(", ".join(self.job.tags))
        self.tags.setPlaceholderText("optional, comma separated")
        self.check_after = QCheckBox("Check repository integrity after each backup")
        self.check_after.setChecked(self.job.check_after_backup)
        form.addRow("Name", self.name)
        form.addRow("Repository", self.repository)
        form.addRow("Back up", self.sources)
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
            "Example: **/node_modules or /home/me/Downloads"
        ))
        form.addRow("Exclude patterns", self.excludes)
        form.addRow("Skip folders containing", self.exclude_if_present)
        form.addRow("Skip files larger than", self.exclude_larger)
        form.addRow("", self.exclude_caches)
        form.addRow("", self.one_file_system)
        return page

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
        page = QWidget()
        form = QFormLayout(page)
        self.schedule_enabled = QCheckBox("Run this job automatically")
        self.schedule_enabled.setChecked(schedule.enabled)
        self.preset = QComboBox()
        self.preset.addItems([*CALENDAR_PRESETS.keys(), CUSTOM_PRESET])
        self.calendar = QLineEdit(schedule.on_calendar)
        self.calendar.setPlaceholderText("systemd OnCalendar expression, e.g. *-*-* 02:00:00")
        match = next((k for k, v in CALENDAR_PRESETS.items() if v == schedule.on_calendar), None)
        self.preset.setCurrentText(match or CUSTOM_PRESET)
        self.preset.currentTextChanged.connect(self._preset_changed)
        self.calendar.textChanged.connect(self._validate_calendar)
        self.persistent = QCheckBox("Catch up on missed runs (e.g. computer was off)")
        self.persistent.setChecked(schedule.persistent)
        self.random_delay = QSpinBox()
        self.random_delay.setRange(0, 720)
        self.random_delay.setSuffix(" min")
        self.random_delay.setValue(schedule.randomized_delay_minutes)
        self.next_run = QLabel()
        form.addRow("", self.schedule_enabled)
        form.addRow("When", self.preset)
        form.addRow("Expression", self.calendar)
        form.addRow("Next run", self.next_run)
        form.addRow("Random delay up to", self.random_delay)
        form.addRow("", self.persistent)
        if not self.state.scheduler.available:
            form.addRow(hint("systemd was not found: schedules are saved but not installed."))
        else:
            form.addRow(hint(
                "Scheduled jobs run as systemd user timers, even when YABackup is closed."
            ))
        self._validate_calendar()
        return page

    def _preset_changed(self, text: str) -> None:
        if text in CALENDAR_PRESETS:
            self.calendar.setText(CALENDAR_PRESETS[text])

    def _validate_calendar(self) -> bool:
        try:
            next_run = validate_calendar(self.calendar.text())
        except SchedulerError as exc:
            self.next_run.setText(f"<span style='color:#c0392b'>{exc}</span>")
            return False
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
        job.schedule = Schedule(
            enabled=self.schedule_enabled.isChecked(),
            on_calendar=self.calendar.text().strip(),
            persistent=self.persistent.isChecked(),
            randomized_delay_minutes=self.random_delay.value(),
        )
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
        if self.schedule_enabled.isChecked() and not self._validate_calendar():
            return "The schedule expression is not valid."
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
