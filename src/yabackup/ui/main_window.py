"""Main window: sidebar navigation, pages, tray icon."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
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
from yabackup.ui.guides import GuidesPage
from yabackup.ui.history_page import HistoryPage
from yabackup.ui.jobs_page import JobsPage
from yabackup.ui.repositories_page import RepositoriesPage
from yabackup.ui.restic_setup import ResticBanner, ResticSetupDialog
from yabackup.ui.settings_page import SettingsPage
from yabackup.ui.snapshots_page import SnapshotsPage
from yabackup.ui.state import AppState
from yabackup.ui.tray_spinner import TraySpinner
from yabackup.ui.widgets import confirm, icon

SP = QStyle.StandardPixmap


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self._quitting = False
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 720)
        self.setWindowIcon(app_icon())

        self.jobs_page = JobsPage(state)
        self.repositories_page = RepositoriesPage(state)
        self.snapshots_page = SnapshotsPage(state)
        self.history_page = HistoryPage(state)
        self.settings_page = SettingsPage(state)
        self.guides_page = GuidesPage()
        pages = [
            ("Jobs", icon("document-save", SP.SP_DialogSaveButton), self.jobs_page),
            ("Repositories", icon("drive-harddisk", SP.SP_DriveHDIcon), self.repositories_page),
            ("Snapshots & Restore", icon("document-open-recent", SP.SP_DirOpenIcon),
             self.snapshots_page),
            ("History", icon("view-history", SP.SP_FileDialogDetailedView), self.history_page),
            ("Guides", icon("help-contents", SP.SP_DialogHelpButton), self.guides_page),
            ("Settings", icon("configure", SP.SP_FileDialogInfoView), self.settings_page),
        ]

        self.sidebar = QListWidget()
        self.sidebar.setIconSize(QSize(22, 22))
        self.sidebar.setFixedWidth(200)
        self.stack = QStackedWidget()
        for label, page_icon, page in pages:
            QListWidgetItem(page_icon, label, self.sidebar)
            self.stack.addWidget(page)
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        if state.config.repositories:
            self.sidebar.setCurrentRow(0)
        else:  # first start: show how it works
            self.show_guide("getting-started")

        self.restic_banner = ResticBanner()
        self.restic_banner.fix_requested.connect(self.show_restic_setup)
        right = QVBoxLayout()
        right.addWidget(self.restic_banner)
        right.addWidget(self.stack, 1)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(self.sidebar)
        layout.addLayout(right, 1)
        self.setCentralWidget(central)
        self.restic_status = state.restic_status()
        self.restic_banner.show_status(self.restic_status)
        state.restic_changed.connect(self._restic_changed)

        self.tray = self._create_tray()
        self.spinner = TraySpinner(self.tray, app_icon(), self) if self.tray else None
        self._job_progress: dict[str, float] = {}
        state.job_started.connect(self._job_started)
        state.job_finished.connect(self._notify)
        state.config_changed.connect(self._rebuild_tray_menu)

    # -- restic availability ----------------------------------------------

    def _restic_changed(self) -> None:
        self.restic_status = self.state.restic_status()
        self.restic_banner.show_status(self.restic_status)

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
        self.sidebar.setCurrentRow(self.stack.indexOf(self.settings_page))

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
