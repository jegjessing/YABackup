"""GUI tests (offscreen) with pytest-qt."""

import pytest
from PySide6.QtCore import Qt, QTime

from yabackup.config import ConfigStore
from yabackup.history import HistoryStore, RunStatus
from yabackup.models import BackupJob, Frequency, Repository
from yabackup.restic.backends import BackendKind
from yabackup.restic.snapshot_paths import to_snapshot
from yabackup.scheduler import SystemdScheduler
from yabackup.secrets import PASSWORD_FIELD
from yabackup.ui.job_dialog import JobDialog
from yabackup.ui.main_window import MainWindow
from yabackup.ui.repository_dialog import RepositoryDialog
from yabackup.ui.state import AppState


@pytest.fixture
def state(qtbot, secrets, tmp_path):
    state = AppState(ConfigStore(), HistoryStore(), secrets,
                     SystemdScheduler(tmp_path / "units", dry_run=True))
    yield state
    state.tasks.cancel_all()
    state.tasks.wait(10000)


def test_main_window_opens_getting_started_guide_when_empty(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    assert window.stack.currentWidget() is window.guides_page
    assert window.guides_page.browser.current_slug() == "getting-started"
    assert window.sidebar.count() == 7


def test_job_dialog_help_follows_tab(qtbot, state):
    state.save_repository(Repository("Disk", settings={"path": "/mnt/a"}))
    dialog = JobDialog(state)
    qtbot.addWidget(dialog)
    dialog.tabs.setCurrentIndex(2)
    assert dialog._guide_slug() == "retention"


def test_repository_dialog_help_follows_backend(qtbot, state):
    dialog = RepositoryDialog(state)
    qtbot.addWidget(dialog)
    dialog.backend.setCurrentIndex(dialog.backend.findData(BackendKind.SFTP))
    assert dialog._guide_slug() == "synology-sftp"


def test_repository_dialog_builds_backend_fields(qtbot, state):
    dialog = RepositoryDialog(state)
    qtbot.addWidget(dialog)
    dialog.backend.setCurrentIndex(dialog.backend.findData(BackendKind.S3))
    assert set(dialog._field_widgets) == {
        "endpoint", "bucket", "prefix", "region", "access_key", "secret_key"
    }
    dialog.name.setText("Cloud")
    assert "Bucket" in dialog._validate()

    dialog._field_widgets["bucket"].setText("b")
    dialog._field_widgets["access_key"].setText("AK")
    dialog._field_widgets["secret_key"].setText("SK")
    dialog.password.setText("long enough pw")
    dialog.password_confirm.setText("different")
    assert dialog._validate() == "The passwords do not match."
    dialog.password_confirm.setText("long enough pw")
    assert dialog._validate() == ""

    repo = dialog.result_repository()
    assert repo.settings["bucket"] == "b"
    assert "secret_key" not in repo.settings
    assert dialog.result_secrets() == {"secret_key": "SK", "password": "long enough pw"}


def test_editing_repository_does_not_mutate_until_saved(qtbot, state):
    repo = Repository("Disk", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    dialog = RepositoryDialog(state, repo)
    qtbot.addWidget(dialog)
    dialog._field_widgets["path"].setText("/mnt/b")
    dialog.result_repository()
    dialog.reject()
    assert state.config.repository(repo.id).settings["path"] == "/mnt/a"
    assert dialog._validate() == ""  # existing password is kept


def test_job_dialog_validation_and_result(qtbot, state):
    repo = Repository("Disk", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    dialog = JobDialog(state)
    qtbot.addWidget(dialog)
    assert dialog._validate() == "Please give the job a name."
    dialog.name.setText("Home")
    assert "at least one folder" in dialog._validate()
    dialog.sources.add_path("/home/me")
    dialog.retention_enabled.setChecked(True)
    for spin in dialog.keep_spins.values():
        spin.setValue(0)
    assert "keeps nothing" in dialog._validate()
    dialog.keep_spins["keep_daily"].setValue(7)
    dialog.schedule_enabled.setChecked(True)
    dialog.frequency.setCurrentIndex(dialog.frequency.findData(Frequency.DAILY))
    dialog.time_edit.setTime(QTime(2, 0))
    assert dialog._validate() == ""

    job = dialog.result_job()
    assert job.repository_id == repo.id
    assert job.sources == ["/home/me"]
    assert job.retention.keep_daily == 7 and job.retention.enabled
    assert job.schedule.frequency == Frequency.DAILY and job.schedule.time == "02:00"


def test_full_backup_and_browse_through_gui(qtbot, state, restic_binary, tmp_path,
                                            source_tree, secrets):
    state.config.settings.restic_path = restic_binary
    repo = Repository("Disk", BackendKind.LOCAL, {"path": str(tmp_path / "repo")})
    secrets.set(repo.id, PASSWORD_FIELD, "a good password")
    state.save_repository(repo)
    state.client(repo).init()
    job = BackupJob("Docs", repo.id, sources=[str(source_tree)])
    state.save_job(job)

    window = MainWindow(state)
    qtbot.addWidget(window)
    jobs_page = window.jobs_page
    jobs_page.table.selectRow(0)
    with qtbot.waitSignal(state.job_finished, timeout=60000) as finished:
        jobs_page.run_selected()
    record = finished.args[0]
    assert record.status == RunStatus.SUCCESS, record.message
    assert jobs_page.cards[job.id].cancel_button.text() == "Dismiss"
    assert jobs_page.table.item(0, 5).text().startswith("OK")

    page = window.snapshots_page
    page.refresh()
    qtbot.waitUntil(lambda: page.table.rowCount() == 1, timeout=30000)
    page.table.selectRow(0)
    root = page.tree.topLevelItem(0)
    qtbot.waitUntil(
        lambda: root.childCount() > 0 and root.child(0).text(0) != "Loading…", timeout=30000
    )
    top = to_snapshot(str(source_tree)).split("/")[1]  # the drive letter on Windows
    assert root.child(0).text(0) == top

    # Ticking a folder means the whole folder; nested ticks are implied.
    folder = root.child(0)
    folder.setCheckState(0, Qt.CheckState.Checked)
    assert page.checked_paths() == ["/" + top]

    root.setCheckState(0, Qt.CheckState.Checked)
    assert folder.checkState(0) == Qt.CheckState.Checked
    assert page.checked_paths() == []  # root ticked = everything

    root.setCheckState(0, Qt.CheckState.Unchecked)
    assert folder.checkState(0) == Qt.CheckState.Unchecked
    assert page.checked_paths() == []


def test_banner_shown_when_restic_missing_and_hidden_after_install(
    qtbot, state, monkeypatch, tmp_path, restic_binary
):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    window = MainWindow(state)
    qtbot.addWidget(window)
    assert not window.restic_status.ok
    assert not window.restic_banner.isHidden()

    from yabackup.ui.restic_setup import ResticSetupDialog

    dialog = ResticSetupDialog(state, window.restic_status, window)
    qtbot.addWidget(dialog)
    dialog._installed(restic_binary)  # as if the download just finished
    assert state.config.settings.restic_path == restic_binary
    assert window.restic_status.ok
    assert window.restic_banner.isHidden()
    assert window.settings_page.restic_path.text() == restic_binary


def test_edit_dialog_can_create_repository(qtbot, state):
    repo = Repository("NAS", BackendKind.SFTP, {"host": "nas", "path": "/var/x"})
    state.save_repository(repo)
    dialog = RepositoryDialog(state, repo)
    qtbot.addWidget(dialog)
    assert dialog.use_existing.isChecked()  # editing defaults to "existing"
    assert not dialog.should_initialize

    dialog._test_failed("No repository was found at this location. Check the path…")
    assert "Create a new repository" in dialog.status.text()

    dialog.create_new.setChecked(True)
    dialog._field_widgets["path"].setText("/home/backup/restic")
    assert dialog._validate() == ""  # stored password is reused
    assert dialog.should_initialize
    dialog._test_failed("No repository was found at this location. Check the path…")
    assert "will be created" in dialog.status.text()


def test_dry_run_dialog_lists_files(qtbot, state, restic_binary, tmp_path, source_tree,
                                    secrets):
    from yabackup.ui.dry_run_dialog import CHANGED, EXCLUDED, NEW, DryRunDialog

    state.config.settings.restic_path = restic_binary
    repo = Repository("Disk", BackendKind.LOCAL, {"path": str(tmp_path / "repo")})
    secrets.set(repo.id, PASSWORD_FIELD, "a good password")
    state.save_repository(repo)
    state.client(repo).init()
    job = BackupJob("Docs", repo.id, sources=[str(source_tree)], excludes=["*.tmp"])

    dialog = DryRunDialog(state, job)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.status.text().startswith(("Done", "Dry run failed")),
                    timeout=30000)
    assert dialog.status.text().startswith("Done"), dialog.status.toolTip()
    assert dialog.counts[NEW] == 2 and dialog.counts[CHANGED] == 0
    assert dialog.counts[EXCLUDED] == 1
    assert dialog.proxy.rowCount() == 2  # default filter: new and changed

    dialog.filter.setCurrentText("Excluded")
    assert dialog.proxy.rowCount() == 1
    dialog.filter.setCurrentText("All included")
    dialog.search.setText("report")
    assert dialog.proxy.rowCount() == 1
    assert state.client(repo).snapshots() == []  # nothing written


def test_only_backups_and_restores_count_as_busy(qtbot, state):
    import threading

    release = threading.Event()
    quick = state.tasks.start(lambda _task: release.wait(5))
    assert not state.tasks.busy  # a folder listing must not block quitting
    important = state.tasks.start(lambda _task: release.wait(5), important=True)
    assert state.tasks.busy
    release.set()
    qtbot.waitUntil(lambda: not state.tasks.is_running(important), timeout=5000)
    qtbot.waitUntil(lambda: not state.tasks.is_running(quick), timeout=5000)
    assert not state.tasks.busy


def test_settings_toggle_start_on_login_writes_and_removes_autostart(qtbot, state):
    from yabackup import autostart
    from yabackup.ui.settings_page import SettingsPage

    page = SettingsPage(state)
    qtbot.addWidget(page)
    assert not page.start_on_login.isChecked()

    page.start_on_login.setChecked(True)
    page.save()
    assert autostart.is_enabled()
    assert SettingsPage(state).start_on_login.isChecked()

    page.start_on_login.setChecked(False)
    page.save()
    assert not autostart.is_enabled()


def test_minimized_start_keeps_window_hidden_only_with_tray(qtbot, state):
    from yabackup.app import show_initial_window

    window = MainWindow(state)
    qtbot.addWidget(window)
    window.tray = object()
    show_initial_window(window, minimized=True)
    assert not window.isVisible()

    window.tray = None
    show_initial_window(window, minimized=True)
    assert window.isVisible()


def test_job_dialog_structured_schedule(qtbot, state):
    repo = Repository("Disk", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    job = BackupJob("Home", repo.id, sources=["/home/me"])
    job.schedule.enabled = True
    job.schedule.frequency = Frequency.WEEKLY
    job.schedule.weekdays = [0, 3]
    job.schedule.time = "03:00"
    dialog = JobDialog(state, job)
    qtbot.addWidget(dialog)
    assert [b.isChecked() for b in dialog.weekday_boxes] == [True, False, False, True,
                                                            False, False, False]
    assert dialog._validate() == ""
    for box in dialog.weekday_boxes:
        box.setChecked(False)
    assert "not valid" in dialog._validate()
    assert "at least one day" in dialog.next_run.text()

    dialog.frequency.setCurrentIndex(dialog.frequency.findData(Frequency.HOURLY))
    dialog.minute.setValue(15)
    result = dialog.result_job().schedule
    assert (result.frequency, result.time) == (Frequency.HOURLY, "00:15")
    form = dialog.schedule_form
    assert form.isRowVisible(dialog.minute) and not form.isRowVisible(dialog.time_edit)


def test_custom_frequency_offered_only_with_systemd(qtbot, state):
    from yabackup.scheduler import LaunchdScheduler

    state.save_repository(Repository("Disk", settings={"path": "/mnt/a"}))
    dialog = JobDialog(state)
    qtbot.addWidget(dialog)
    assert dialog.frequency.findData(Frequency.CUSTOM) >= 0
    state.scheduler = LaunchdScheduler(dry_run=True)
    dialog = JobDialog(state)
    qtbot.addWidget(dialog)
    assert dialog.frequency.findData(Frequency.CUSTOM) == -1


def test_jobs_page_schedule_column(qtbot, state):
    repo = Repository("Disk", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    job = BackupJob("Home", repo.id, sources=["/home/me"])
    job.schedule.enabled = True
    job.schedule.frequency = Frequency.WEEKLY
    job.schedule.weekdays = [0, 3]
    job.schedule.time = "03:00"
    state.save_job(job)
    window = MainWindow(state)
    qtbot.addWidget(window)
    assert window.jobs_page.table.item(0, 3).text() == "Mon, Thu at 03:00"


def test_unticking_in_sources_and_exclude_patterns_stay_in_step(qtbot, state, source_tree):
    from yabackup import selection

    state.save_repository(Repository("Disk", settings={"path": "/mnt/a"}))
    dialog = JobDialog(state)
    qtbot.addWidget(dialog)
    dialog.sources.add_path(str(source_tree))
    docs = str(source_tree / "docs")
    report = str(source_tree / "docs" / "report.txt")

    # Unticking a folder adds its path to the patterns.
    item = dialog.sources.item_for(docs)
    item.setCheckState(0, Qt.CheckState.Unchecked)
    lines = dialog.excludes.toPlainText().splitlines()
    assert lines[-1] == selection.escape(docs)
    assert dialog.sources.item_for(report).checkState(0) == Qt.CheckState.Unchecked

    # Ticking it again removes the line.
    dialog.sources.item_for(docs).setCheckState(0, Qt.CheckState.Checked)
    assert selection.escape(docs) not in dialog.excludes.toPlainText().splitlines()

    # Typing a full path into the patterns unticks that item.
    dialog.excludes.setPlainText(dialog.excludes.toPlainText() + "\n" + selection.escape(report))
    assert dialog.sources.item_for(report).checkState(0) == Qt.CheckState.Unchecked
    assert dialog.sources.item_for(docs).checkState(0) == Qt.CheckState.PartiallyChecked
    assert "some items left out" in dialog.sources.tree.topLevelItem(0).text(0)
    assert dialog.sources.paths() == [str(source_tree)]
