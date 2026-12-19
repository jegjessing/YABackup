"""Overview page: card colours, job health, getting started (offscreen)."""

from datetime import datetime, timedelta

import pytest

from yabackup.config import Config, ConfigStore
from yabackup.history import HistoryStore, RunRecord, RunStatus
from yabackup.models import BackupJob, Frequency, Repository, Schedule
from yabackup.overview import (
    Tone,
    all_job_health,
    format_when,
    job_health,
    jobs_card,
    last_backup_card,
    protected_card,
    repositories_card,
    schedule_interval,
    setup_steps,
)
from yabackup.scheduler import SystemdScheduler
from yabackup.ui.main_window import MainWindow
from yabackup.ui.state import AppState

NOW = datetime(2026, 12, 18, 14, 0).astimezone()


def run(job: BackupJob, hours_ago: float, status=RunStatus.SUCCESS, message="",
        size=0, files=0) -> RunRecord:
    started = (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
    summary = {"total_bytes_processed": size, "total_files_processed": files} if size else {}
    return RunRecord(job.id, job.name, "backup", started, finished=started, status=status,
                     message=message, summary=summary, snapshot_id="abc12345" if size else "")


def daily_job(name="Docs", enabled=True) -> BackupJob:
    return BackupJob(name, "r1", schedule=Schedule(enabled=enabled, frequency=Frequency.DAILY,
                                                   time="02:00"))


# -- job health ---------------------------------------------------------------


def test_never_run_is_neutral_not_green():
    health = job_health(daily_job(), [], NOW)
    assert health.tone == Tone.NEUTRAL
    assert health.result == "Not run yet"
    card = last_backup_card([health], NOW)
    assert card.tint == "slate"
    assert card.value == "Never"


def test_no_jobs_at_all_is_neutral():
    card = last_backup_card([], NOW)
    assert card.tint == "slate"
    assert "Create a job" in card.detail


def test_recent_success_is_good():
    job = daily_job()
    health = job_health(job, [run(job, 2, size=10)], NOW)
    assert health.tone == Tone.GOOD
    assert health.result == "Succeeded 2 h ago"
    card = last_backup_card([health], NOW)
    assert card.tint == "green"
    assert card.value == "2 h ago"
    assert card.detail.startswith("Docs · today")


def test_warning_needs_attention_with_first_line_as_reason():
    job = daily_job()
    record = run(job, 1, RunStatus.WARNING, "Backup saved. 3 files unreadable.\n\nmore", 10)
    health = job_health(job, [record], NOW)
    assert health.tone == Tone.ATTENTION
    assert health.reason == "Backup saved. 3 files unreadable."
    assert last_backup_card([health], NOW).tint == "amber"


def test_overdue_scheduled_job_needs_attention():
    job = daily_job()
    assert job_health(job, [run(job, 47)], NOW).tone == Tone.GOOD
    late = job_health(job, [run(job, 49)], NOW)
    assert late.tone == Tone.ATTENTION
    assert late.result.startswith("Overdue")
    # A job without a schedule is never overdue.
    manual = daily_job(enabled=False)
    assert job_health(manual, [run(manual, 24 * 90)], NOW).tone == Tone.GOOD


def test_failed_last_run_is_a_problem_even_after_older_success():
    job = daily_job()
    runs = [run(job, 1, RunStatus.FAILED, "Fatal: unable to open repository\ndetails"),
            run(job, 25, size=100)]
    health = job_health(job, runs, NOW)
    assert health.tone == Tone.PROBLEM
    assert health.reason == "Fatal: unable to open repository"
    assert health.last_good is runs[1]
    card = last_backup_card([health], NOW)
    assert card.tint == "red"
    assert card.value == "yesterday"  # the newest saved snapshot
    assert card.detail == "Docs failed"


def test_cancelled_needs_attention():
    job = daily_job()
    assert job_health(job, [run(job, 1, RunStatus.CANCELLED)], NOW).tone == Tone.ATTENTION


def test_worst_job_decides_the_card_colour():
    good, bad, fresh = daily_job("A"), daily_job("B"), daily_job("C")
    config = Config(jobs=[good, bad, fresh])
    runs = [run(bad, 1, RunStatus.FAILED, "boom"), run(good, 2, size=5)]
    health = all_job_health(config, runs, NOW)
    assert [h.tone for h in health] == [Tone.GOOD, Tone.PROBLEM, Tone.NEUTRAL]
    assert last_backup_card(health, NOW).tint == "red"
    # Only failures: there is no saved snapshot to show.
    only_bad = all_job_health(Config(jobs=[bad]), runs, NOW)
    assert last_backup_card(only_bad, NOW).value == "None saved"


def test_weekly_interval_is_the_longest_gap():
    schedule = Schedule(frequency=Frequency.WEEKLY, weekdays=[0, 2])
    assert schedule_interval(schedule) == timedelta(days=5)
    assert schedule_interval(Schedule(frequency=Frequency.CUSTOM)) is None


# -- info cards -----------------------------------------------------------------


def test_jobs_card_counts_and_next_run():
    config = Config(jobs=[daily_job("A"), daily_job("B", enabled=False)])
    card = jobs_card(config, NOW)
    assert card.tint == "blue"
    assert card.value == "2"
    assert card.detail == "1 scheduled · next tomorrow 02:00"
    assert jobs_card(Config(), NOW).detail == "No jobs yet"


def test_format_when():
    naive = NOW.replace(tzinfo=None)
    assert format_when(naive + timedelta(hours=1), naive) == "today 15:00"
    assert format_when(datetime(2026, 12, 22, 2, 0), naive) == "Tue 22 Dec 02:00"


def test_protected_data_adds_newest_saved_snapshot_per_job():
    a, b = daily_job("A"), daily_job("B")
    runs = [run(a, 1, size=1024 ** 3, files=10), run(a, 30, size=5, files=1),
            run(b, 2, RunStatus.FAILED), run(b, 26, size=1024 ** 3, files=5)]
    health = all_job_health(Config(jobs=[a, b]), runs, NOW)
    card = protected_card(health)
    assert card.tint == "violet"
    assert card.value == "2.0 GiB"
    assert card.detail == "15 files in 2 jobs"
    assert protected_card([]).value == "—"


def test_protected_data_uses_singular_for_one_file():
    a = daily_job("A")
    health = all_job_health(Config(jobs=[a]), [run(a, 1, size=6, files=1)], NOW)
    assert protected_card(health).detail == "1 file in 1 job"


def test_repositories_card():
    repo = Repository("Disk", id="r1")
    card = repositories_card(Config(repositories=[repo], jobs=[daily_job()]))
    assert (card.tint, card.value, card.detail) == ("teal", "1", "Disk")


def test_setup_steps_follow_progress():
    config = Config()
    assert [s.done for s in setup_steps(config, [])] == [False] * 4
    job = daily_job()
    config = Config(repositories=[Repository("Disk", id="r1")], jobs=[job])
    health = all_job_health(config, [run(job, 1, size=1)], NOW)
    assert [s.done for s in setup_steps(config, health)] == [True, True, True, False]
    config.settings.restore_tested = True
    assert all(s.done for s in setup_steps(config, health))


# -- page -----------------------------------------------------------------------


@pytest.fixture
def state(qtbot, secrets, tmp_path):
    state = AppState(ConfigStore(), HistoryStore(), secrets,
                     SystemdScheduler(tmp_path / "units", dry_run=True))
    yield state
    state.tasks.cancel_all()
    state.tasks.wait(10000)


def test_overview_is_first_and_shown_at_startup(qtbot, state):
    state.save_repository(Repository("Disk", id="r1", settings={"path": "/mnt/a"}))
    window = MainWindow(state)
    qtbot.addWidget(window)
    assert window.sidebar.buttons[0].accessibleName() == "Overview"
    assert window.stack.currentWidget() is window.overview_page


def test_get_started_steps_navigate(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    page = window.overview_page
    assert page.setup_card.isVisibleTo(page)
    targets = {row.step.key: row for row in page.step_rows()}
    expected = {"repository": window.repositories_page, "job": window.jobs_page,
                "backup": window.jobs_page, "restore": window.snapshots_page}
    for key, widget in expected.items():
        targets[key].go.click()
        assert window.stack.currentWidget() is widget, key


def test_health_rows_link_to_history_and_refresh(qtbot, state):
    repo = Repository("Disk", id="r1", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    job = BackupJob("Docs", repo.id)
    state.save_job(job)
    window = MainWindow(state)
    qtbot.addWidget(window)
    page = window.overview_page
    assert page.health_rows()[0].view is None  # never run: nothing to open
    record = RunRecord(job.id, job.name, "backup", "2026-12-18T10:00:00+01:00",
                       finished="2026-12-18T10:01:00+01:00", status=RunStatus.FAILED,
                       message="Fatal: wrong password")
    state.history.append(record)
    state.history_changed.emit()
    row = page.health_rows()[0]
    assert row.reason.text() == "Fatal: wrong password"
    assert page.cards[0].data.tint == "red"
    row.view.click()
    assert window.stack.currentWidget() is window.history_page
    selected = window.history_page.table.selectionModel().selectedRows()
    assert [index.row() for index in selected] == [0]


def test_setup_card_hides_when_complete_or_dismissed(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    page = window.overview_page
    page.hide_setup.click()
    assert state.config.settings.setup_hidden
    assert not page.setup_card.isVisibleTo(page)


def test_maintenance_button_checks_the_chosen_repository(qtbot, state, monkeypatch):
    repo = Repository("Disk", id="r1", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    window = MainWindow(state)
    qtbot.addWidget(window)
    calls = []
    monkeypatch.setattr(window.repositories_page, "check", calls.append)
    window.overview_page.verify_button.click()
    assert calls == ["10%"]
    assert window.repositories_page.selected_repository().id == "r1"
    assert window.stack.currentWidget() is window.repositories_page
