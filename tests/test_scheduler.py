import pytest

from yabackup.models import BackupJob, Schedule
from yabackup.scheduler import (
    SchedulerError,
    SystemdScheduler,
    render_units,
    validate_calendar,
)


def test_render_units():
    job = BackupJob("Docs", "r", id="j1", schedule=Schedule(True, "*-*-* 02:00:00", True, 10))
    units = render_units(job, python="/usr/bin/python3")
    assert units.timer_name == "yabackup-j1.timer"
    assert 'ExecStart="/usr/bin/python3" "-m" "yabackup" "run-job" "j1"' in units.service
    assert "OnCalendar=*-*-* 02:00:00" in units.timer
    assert "Persistent=true" in units.timer
    assert "RandomizedDelaySec=600" in units.timer


def test_install_and_remove_write_unit_files(tmp_path):
    scheduler = SystemdScheduler(tmp_path, dry_run=True)
    job = BackupJob("Docs", "r", id="j1", schedule=Schedule(enabled=True, on_calendar="daily"))
    scheduler.apply(job)
    assert (tmp_path / "yabackup-j1.timer").exists()
    job.schedule.enabled = False
    scheduler.apply(job)
    assert not (tmp_path / "yabackup-j1.timer").exists()


def test_validate_calendar_rejects_garbage():
    with pytest.raises(SchedulerError):
        validate_calendar("")
    with pytest.raises(SchedulerError):
        validate_calendar("daily\nExecStart=evil")
    try:
        validate_calendar("not a calendar")
    except SchedulerError:
        pass
    else:
        import shutil

        assert shutil.which("systemd-analyze") is None
