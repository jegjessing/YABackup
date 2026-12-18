"""Main window: sidebar navigation, pages, tray icon."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from yabackup import APP_NAME
from yabackup.history import RunRecord, RunStatus
from yabackup.notify import describe
from yabackup.restic.parser import Progress
from yabackup.ui import theme
from yabackup.ui.guides import GuidesPage
from yabackup.ui.history_page import HistoryPage
from yabackup.ui.jobs_page import JobsPage
from yabackup.ui.overview_page import OverviewPage
from yabackup.ui.repositories_page import RepositoriesPage
from yabackup.ui.restic_setup import ResticBanner, ResticSetupDialog
from yabackup.ui.settings_page import SettingsPage
from yabackup.ui.shell import Sidebar, StatusLine
from yabackup.ui.snapshots_page import SnapshotsPage
from yabackup.ui.state import AppState
from yabackup.ui.tray_spinner import TraySpinner
from yabackup.ui.widgets import confirm

SP = QStyle.StandardPixmap


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        theme.ensure(state.config.settings.theme)
        self._quitting = False
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)
        self.setWindowIcon(app_icon())

        self.overview_page = OverviewPage(state)
        self.jobs_page = JobsPage(state)
        self.repositories_page = RepositoriesPage(state)
        self.snapshots_page = SnapshotsPage(state)
        self.history_page = HistoryPage(state)
        self.settings_page = SettingsPage(state)
        self.guides_page = GuidesPage()
        pages = [
            ("Overview", "layout-dashboard", self.overview_page),
            ("Jobs", "hard-drive-upload", self.jobs_page),
            ("Repositories", "database", self.repositories_page),
            ("Snapshots & Restore", "rotate-ccw-clock", self.snapshots_page),
            ("History", "list-clock", self.history_page),
            ("Guides", "book-open", self.guides_page),
            ("Settings", "settings", self.settings_page),
        ]

        self.sidebar = Sidebar()
        self.stack = QStackedWidget()
        for label, icon_name, page in pages:
            self.sidebar.add_page(
                label, theme.icon(icon_name, "sidebar_text", checked="sidebar_active_text")
            )
            self.stack.addWidget(page)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.page_keys = {
            "overview": self.overview_page, "jobs": self.jobs_page,
            "repositories": self.repositories_page, "snapshots": self.snapshots_page,
            "history": self.history_page, "guides": self.guides_page,
            "settings": self.settings_page,
        }
        self.overview_page.navigate.connect(self.show_page)
        self.overview_page.open_run.connect(self.show_run)
        self.overview_page.maintenance_requested.connect(self.run_maintenance)
        self.sidebar.set_collapsed(state.config.settings.sidebar_collapsed)
        self.sidebar.collapsed_changed.connect(self._sidebar_collapsed)
        if state.config.repositories:
            self.sidebar.setCurrentRow(0)
        else:  # first start: show how it works
            self.show_guide("getting-started")

        self.restic_banner = ResticBanner()
        self.restic_banner.fix_requested.connect(self.show_restic_setup)
        self.status_line = StatusLine(state)
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(0, 0, 0, 12)
        top_layout.addStretch()
        top_layout.addWidget(self.status_line)

        content = QWidget()
        content.setObjectName("Content")
        right = QVBoxLayout(content)
        right.setContentsMargins(32, 16, 32, 24)
        right.setSpacing(18)
        right.addWidget(top_bar)
        right.addWidget(self.restic_banner)
        right.addWidget(self.stack, 1)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(content, 1)
        self.setCentralWidget(central)
        self.restic_status = state.restic_status()
        self._show_restic_status()
        state.restic_changed.connect(self._restic_changed)
        # Colours set on table items are resolved at refresh time.
        theme.manager().changed.connect(self._theme_changed)

        self.tray = self._create_tray()
        self.spinner = TraySpinner(self.tray, app_icon(), self) if self.tray else None
        self._job_progress: dict[str, float] = {}
        state.job_started.connect(self._job_started)
        state.job_finished.connect(self._notify)
        state.config_changed.connect(self._rebuild_tray_menu)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_focused_nav", False):  # start keyboard focus on the menu
            self._focused_nav = True
            row = self.sidebar.currentRow()
            if row >= 0:
                self.sidebar.buttons[row].setFocus()

    # -- restic availability ----------------------------------------------

    def _restic_changed(self) -> None:
        self.restic_status = self.state.restic_status()
        self._show_restic_status()

    def _show_restic_status(self) -> None:
        self.restic_banner.show_status(self.restic_status)
        self.sidebar.show_restic(self.restic_status)
        self.status_line.set_restic_ok(self.restic_status.ok)

    def _theme_changed(self, _tokens) -> None:
        self.jobs_page.refresh()
        self.history_page.refresh()

    def _sidebar_collapsed(self, collapsed: bool) -> None:
        self.state.config.settings.sidebar_collapsed = collapsed
        self.state.store.save(self.state.config)  # a view preference: no config_changed

    def check_restic_on_startup(self) -> None:
        """Alert right away if restic is missing or too old."""
        if not self.restic_status.ok:
            self.show_restic_setup()

    def show_restic_setup(self) -> None:
        dialog = ResticSetupDialog(self.state, self.restic_status, self)
        dialog.open_settings.connect(self._open_settings)
        dialog.exec()

    def show_guide(self, slug: str) -> None:
        self.sidebar.setCurrentRow(self.stack.indexOf(self.guides_page))
        self.guides_page.browser.open(slug)

    def _open_settings(self) -> None:
        self.show_page("settings")

    def show_page(self, key: str) -> None:
        self.sidebar.setCurrentRow(self.stack.indexOf(self.page_keys[key]))

    def show_run(self, record: RunRecord) -> None:
        self.show_page("history")
        self.history_page.select_run(record)

    def run_maintenance(self, repository_id: str, read_data_subset: str) -> None:
        """Run a repository check from the Overview; its output shows on the Repositories page."""
        self.show_page("repositories")
        if self.repositories_page.select_repository(repository_id):
            self.repositories_page.check(read_data_subset)

    # -- tray -------------------------------------------------------------

    def _create_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip(APP_NAME)
        tray.activated.connect(self._tray_activated)
        self._tray_menu = QMenu(self)
        tray.setContextMenu(self._tray_menu)
        self.tray = tray
        self._rebuild_tray_menu()
        tray.show()
        return tray

    def _rebuild_tray_menu(self) -> None:
        if not getattr(self, "tray", None):
            return
        menu = self._tray_menu
        menu.clear()
        menu.addAction("Show YABackup", self.show_and_raise)
        run_menu = menu.addMenu("Run backup now")
        for job in self.state.config.jobs:
            action = QAction(job.name, run_menu)
            action.triggered.connect(lambda _checked=False, j=job: self.jobs_page.run_job(j))
            run_menu.addAction(action)
        run_menu.setEnabled(bool(self.state.config.jobs))
        menu.addSeparator()
        menu.addAction("Quit", self.quit)

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.show_and_raise()

    def show_and_raise(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def _job_started(self, job_id: str, task) -> None:
        self._job_progress[job_id] = 0.0

        def on_event(event, jid=job_id) -> None:
            if isinstance(event, Progress):
                self._job_progress[jid] = event.percent_done
                self._update_activity()

        task.signals.event.connect(on_event)
        task.signals.finished.connect(self._update_activity)
        self._update_activity()

    def _update_activity(self) -> None:
        """Spin the tray icon and describe progress while backup jobs run."""
        running = self.state.running_jobs
        for job_id in list(self._job_progress):
            if job_id not in running:
                del self._job_progress[job_id]
        if not self.tray or not self.spinner:
            return
        if not running:
            self.spinner.stop()
            self.tray.setToolTip(APP_NAME)
            return
        self.spinner.start()
        lines = []
        for job_id in running:
            try:
                name = self.state.config.job(job_id).name
            except KeyError:
                name = job_id
            lines.append(f"Backing up {name}: {self._job_progress.get(job_id, 0):.0%}")
        self.tray.setToolTip(f"{APP_NAME}\n" + "\n".join(lines))

    def _notify(self, record: RunRecord) -> None:
        if not (self.tray and self.state.config.settings.notifications):
            return
        title, body = describe(record)
        level = {
            RunStatus.SUCCESS: QSystemTrayIcon.MessageIcon.Information,
            RunStatus.WARNING: QSystemTrayIcon.MessageIcon.Warning,
            RunStatus.FAILED: QSystemTrayIcon.MessageIcon.Critical,
            RunStatus.CANCELLED: QSystemTrayIcon.MessageIcon.Information,
        }[record.status]
        self.tray.showMessage(title, body, level, 8000)

    # -- closing ----------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self.tray and self.state.config.settings.close_to_tray:
            self.hide()
            event.ignore()
            return
        if self.state.tasks.busy and not confirm(
            self, "Backup running",
            "A backup or restore is still running. Cancel it and quit?",
        ):
            self._quitting = False
            event.ignore()
            return
        self.state.tasks.cancel_all()
        self.state.tasks.wait(20000)
        if self.tray:
            self.tray.hide()
        event.accept()
        from PySide6.QtWidgets import QApplication

        QApplication.quit()

    def quit(self) -> None:
        self._quitting = True
        self.close()


def app_icon() -> QIcon:
    themed = QIcon.fromTheme("backup")
    if themed.isNull():
        themed = QIcon.fromTheme("drive-harddisk")
    if themed.isNull():
        from PySide6.QtWidgets import QApplication

        themed = QApplication.style().standardIcon(SP.SP_DriveHDIcon)
    return themed
