"""Schedules: model, migration, and the systemd / launchd / Task Scheduler backends."""

import plistlib
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path

import pytest

from yabackup import system
from yabackup.config import ConfigStore
from yabackup.models import BackupJob, Frequency, Schedule
from yabackup.scheduler import (
    LaunchdScheduler,
    SchedulerError,
    SystemdScheduler,
    TaskSchedulerScheduler,
    calendar,
    default_scheduler,
    launchd,
    render_units,
    systemd,
    validate_calendar,
    windows,
)

NS = {"t": windows.NAMESPACE}


def job_with(**schedule) -> BackupJob:
    return BackupJob("Docs", "r", id="j1", schedule=Schedule(enabled=True, **schedule))


# -- model and migration ------------------------------------------------------


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("hourly", {"frequency": "hourly", "time": "00:00"}),
        ("*-*-* 00/6:00:00", {"frequency": "hours", "time": "00:00", "interval_hours": 6}),
        ("*-*-* 02:00:00", {"frequency": "daily", "time": "02:00"}),
        ("*-*-* 12:30:00", {"frequency": "daily", "time": "12:30"}),
        ("Mon *-*-* 03:00:00", {"frequency": "weekly", "time": "03:00", "weekdays": [0]}),
        ("*-*-01 04:00:00", {"frequency": "monthly", "time": "04:00", "day_of_month": 1}),
        ("daily", {"frequency": "daily", "time": "00:00"}),
        ("Mon,Thu *-*-* 3:05", {"frequency": "weekly", "time": "03:05", "weekdays": [0, 3]}),
        ("Mon..Fri 09:00", {"frequency": "custom", "on_calendar": "Mon..Fri 09:00"}),
        ("*-*-31 01:00:00", {"frequency": "custom", "on_calendar": "*-*-31 01:00:00"}),
        ("*-*-* 00/5:00:00", {"frequency": "custom", "on_calendar": "*-*-* 00/5:00:00"}),
    ],
)
def test_migrate_old_on_calendar(expression, expected):
    schedule = Schedule.from_dict({"enabled": True, "on_calendar": expression})
    for key, value in expected.items():
        assert getattr(schedule, key) == value
    if expected["frequency"] != "custom":
        assert schedule.on_calendar == ""


def test_old_presets_render_to_same_on_calendar():
    for old in ("*-*-* 00/6:00:00", "*-*-* 02:00:00", "*-*-* 12:30:00",
                "Mon *-*-* 03:00:00", "*-*-01 04:00:00"):
        assert calendar.to_on_calendar(Schedule.from_dict({"on_calendar": old})) == old
    assert calendar.to_on_calendar(Schedule.from_dict({"on_calendar": "hourly"})) == \
        "*-*-* *:00:00"


def test_old_config_file_is_migrated(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        '{"jobs": [{"name": "Home", "repository_id": "r", "id": "a", "schedule": '
        '{"enabled": true, "on_calendar": "Mon *-*-* 03:00:00", "persistent": false, '
        '"randomized_delay_minutes": 5}}]}'
    )
    schedule = ConfigStore(path).load().jobs[0].schedule
    assert schedule.frequency == Frequency.WEEKLY
    assert (schedule.weekdays, schedule.time) == ([0], "03:00")
    assert not schedule.persistent and schedule.randomized_delay_minutes == 5
    # Saved again it round-trips in the new format.
    config = ConfigStore(path).load()
    ConfigStore(path).save(config)
    assert ConfigStore(path).load().jobs[0].schedule == schedule


@pytest.mark.parametrize(
    ("schedule", "text"),
    [
        (Schedule(frequency=Frequency.DAILY, time="02:00"), "Daily at 02:00"),
        (Schedule(frequency=Frequency.WEEKLY, time="03:00", weekdays=[3, 0]),
         "Mon, Thu at 03:00"),
        (Schedule(frequency=Frequency.WEEKLY, time="03:00", weekdays=[0, 1, 2, 3, 4]),
         "Weekdays at 03:00"),
        (Schedule(frequency=Frequency.HOURLY, time="00:15"), "Every hour at :15"),
        (Schedule(frequency=Frequency.EVERY_N_HOURS, time="07:30", interval_hours=6),
         "Every 6 hours from 01:30"),
        (Schedule(frequency=Frequency.MONTHLY, time="04:00", day_of_month=2),
         "Monthly on the 2nd at 04:00"),
        (Schedule(frequency=Frequency.CUSTOM, on_calendar="Mon..Fri 9:00"),
         "Custom: Mon..Fri 9:00"),
    ],
)
def test_describe(schedule, text):
    assert calendar.describe(schedule) == text


def test_next_and_previous_run():
    weekly = Schedule(frequency=Frequency.WEEKLY, time="03:00", weekdays=[0, 3])
    friday = datetime(2026, 12, 18, 12, 0)  # a Friday
    assert calendar.next_run(weekly, friday) == datetime(2026, 12, 21, 3, 0)
    assert calendar.previous_run(weekly, friday) == datetime(2026, 12, 17, 3, 0)
    hours = Schedule(frequency=Frequency.EVERY_N_HOURS, time="02:00", interval_hours=8)
    assert calendar.next_run(hours, friday) == datetime(2026, 12, 18, 18, 0)
    assert calendar.previous_run(hours, datetime(2026, 12, 18, 10, 0)) == \
        datetime(2026, 12, 18, 10, 0)
    monthly = Schedule(frequency=Frequency.MONTHLY, time="04:00", day_of_month=1)
    assert calendar.next_run(monthly, friday) == datetime(2027, 1, 1, 4, 0)
    assert calendar.next_run(Schedule(frequency=Frequency.CUSTOM, on_calendar="x"),
                             friday) is None
    assert calendar.validate(Schedule(frequency=Frequency.WEEKLY, weekdays=[]))


def test_default_scheduler_per_platform(as_platform):
    as_platform("linux")
    assert isinstance(default_scheduler(), SystemdScheduler)
    as_platform("macos")
    assert isinstance(default_scheduler(), LaunchdScheduler)
    as_platform("windows")
    assert isinstance(default_scheduler(), TaskSchedulerScheduler)


# -- systemd ------------------------------------------------------------------


def test_render_units():
    job = job_with(frequency=Frequency.DAILY, time="02:00", randomized_delay_minutes=10)
    units = render_units(job, command=["/usr/bin/python3", "-m", "yabackup"])
    assert units.timer_name == "yabackup-j1.timer"
    assert 'ExecStart="/usr/bin/python3" "-m" "yabackup" "run-job" "j1"' in units.service
    assert 'Environment="PYTHONPATH=' in units.service
    assert "OnCalendar=*-*-* 02:00:00" in units.timer
    assert "Persistent=true" in units.timer
    assert "RandomizedDelaySec=600" in units.timer


def test_render_units_frozen_has_no_pythonpath(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    units = render_units(job_with())
    assert f'ExecStart={systemd._quote(sys.executable)} "run-job" "j1"' in units.service
    assert "PYTHONPATH" not in units.service


def test_custom_expression_is_kept_on_linux():
    job = job_with(frequency=Frequency.CUSTOM, on_calendar="Mon..Fri 09:00")
    assert "OnCalendar=Mon..Fri 09:00" in render_units(job).timer


def test_install_and_remove_write_unit_files(tmp_path):
    scheduler = SystemdScheduler(tmp_path, dry_run=True)
    job = job_with()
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


# -- launchd ------------------------------------------------------------------


def test_launchd_plist_weekly():
    job = job_with(frequency=Frequency.WEEKLY, time="03:15", weekdays=[0, 6],
                   randomized_delay_minutes=20)
    plist = launchd.render_plist(job, installed_at="2026-12-18T10:00:00+01:00")
    assert plist["Label"] == "com.yabackup.job.j1"
    assert plist["ProgramArguments"] == [
        sys.executable, "-m", "yabackup", "run-job", "j1",
        "--random-delay", "20", "--due-since", "2026-12-18T10:00:00+01:00",
    ]
    # launchd counts weekdays from Sunday = 0.
    assert plist["StartCalendarInterval"] == [
        {"Weekday": 1, "Hour": 3, "Minute": 15},
        {"Weekday": 0, "Hour": 3, "Minute": 15},
    ]
    assert plist["RunAtLoad"] is True
    assert plist["StandardOutPath"].endswith("job-j1.log")
    assert "PYTHONPATH" in plist["EnvironmentVariables"]
    plistlib.dumps(plist)  # serializable


@pytest.mark.parametrize(
    ("schedule", "intervals"),
    [
        ({"frequency": Frequency.HOURLY, "time": "00:20"}, [{"Minute": 20}]),
        ({"frequency": Frequency.EVERY_N_HOURS, "time": "01:00", "interval_hours": 8},
         [{"Hour": 1, "Minute": 0}, {"Hour": 9, "Minute": 0}, {"Hour": 17, "Minute": 0}]),
        ({"frequency": Frequency.DAILY, "time": "23:59"}, [{"Hour": 23, "Minute": 59}]),
        ({"frequency": Frequency.MONTHLY, "time": "04:00", "day_of_month": 15},
         [{"Day": 15, "Hour": 4, "Minute": 0}]),
    ],
)
def test_launchd_calendar_intervals(schedule, intervals):
    assert launchd.calendar_intervals(job_with(**schedule)) == intervals


def test_launchd_without_catch_up_has_no_run_at_load():
    plist = launchd.render_plist(job_with(persistent=False))
    assert plist["RunAtLoad"] is False
    assert "--due-since" not in plist["ProgramArguments"]
    assert "--random-delay" not in plist["ProgramArguments"]


def test_launchd_install_and_remove(tmp_path, monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(launchd.subprocess, "run", fake_run)
    scheduler = LaunchdScheduler(tmp_path, uid=501)
    scheduler.dry_run = False
    job = job_with()
    scheduler.apply(job)
    path = tmp_path / "com.yabackup.job.j1.plist"
    assert plistlib.loads(path.read_bytes())["Label"] == "com.yabackup.job.j1"
    assert calls == [
        ["launchctl", "bootout", "gui/501/com.yabackup.job.j1"],
        ["launchctl", "bootstrap", "gui/501", str(path)],
    ]
    assert scheduler.next_run(job)
    calls.clear()
    job.schedule.enabled = False
    scheduler.apply(job)
    assert calls == [["launchctl", "bootout", "gui/501/com.yabackup.job.j1"]]
    assert not path.exists()


def test_launchd_refuses_custom_expression(tmp_path):
    job = job_with(frequency=Frequency.CUSTOM, on_calendar="Mon..Fri 9:00")
    with pytest.raises(SchedulerError, match="only works on Linux"):
        LaunchdScheduler(tmp_path, dry_run=True).install(job)


# -- Windows Task Scheduler -----------------------------------------------------


def parse_task(xml: str) -> ET.Element:
    assert xml.startswith('<?xml version="1.0" encoding="UTF-16"?>')
    return ET.fromstring(xml.split("\n", 1)[1])


def trigger_children(task: ET.Element) -> list[str]:
    trigger = task.find("t:Triggers/t:CalendarTrigger", NS)
    return [child.tag.split("}")[1] for child in trigger]


def test_task_xml_weekly(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\YABackup\YABackup.exe")
    job = job_with(frequency=Frequency.WEEKLY, time="03:00", weekdays=[0, 3],
                   randomized_delay_minutes=15)
    task = parse_task(windows.render_task_xml(job, date(2026, 12, 18), user="PC\\me"))

    assert task.get("version") == "1.3"
    assert trigger_children(task) == ["StartBoundary", "RandomDelay", "ScheduleByWeek"]
    trigger = task.find("t:Triggers/t:CalendarTrigger", NS)
    assert trigger.findtext("t:StartBoundary", namespaces=NS) == "2026-12-18T03:00:00"
    assert trigger.findtext("t:RandomDelay", namespaces=NS) == "PT15M"
    days = trigger.find("t:ScheduleByWeek/t:DaysOfWeek", NS)
    assert [d.tag.split("}")[1] for d in days] == ["Monday", "Thursday"]
    principal = task.find("t:Principals/t:Principal", NS)
    assert principal.findtext("t:LogonType", namespaces=NS) == "InteractiveToken"
    assert principal.findtext("t:UserId", namespaces=NS) == "PC\\me"
    settings = task.find("t:Settings", NS)
    assert settings.findtext("t:StartWhenAvailable", namespaces=NS) == "true"
    assert settings.findtext("t:DisallowStartIfOnBatteries", namespaces=NS) == "false"
    assert settings.findtext("t:StopIfGoingOnBatteries", namespaces=NS) == "false"
    assert settings.findtext("t:ExecutionTimeLimit", namespaces=NS) == "PT0S"
    exec_ = task.find("t:Actions/t:Exec", NS)
    assert exec_.findtext("t:Command", namespaces=NS) == sys.executable
    assert exec_.findtext("t:Arguments", namespaces=NS) == "run-job j1"


def test_task_xml_every_n_hours_and_monthly():
    hours = parse_task(windows.render_task_xml(
        job_with(frequency=Frequency.EVERY_N_HOURS, time="07:30", interval_hours=6,
                 persistent=False),
        date(2026, 12, 18), user="",
    ))
    assert trigger_children(hours) == ["StartBoundary", "Repetition", "ScheduleByDay"]
    trigger = hours.find("t:Triggers/t:CalendarTrigger", NS)
    assert trigger.findtext("t:StartBoundary", namespaces=NS) == "2026-12-18T01:30:00"
    assert trigger.findtext("t:Repetition/t:Interval", namespaces=NS) == "PT6H"
    assert trigger.findtext("t:Repetition/t:Duration", namespaces=NS) == "P1D"
    assert hours.find("t:Principals/t:Principal/t:UserId", NS) is None
    assert hours.findtext("t:Settings/t:StartWhenAvailable", namespaces=NS) == "false"

    monthly = parse_task(windows.render_task_xml(
        job_with(frequency=Frequency.MONTHLY, time="04:00", day_of_month=28),
        date(2026, 12, 18), user="",
    ))
    by_month = monthly.find("t:Triggers/t:CalendarTrigger/t:ScheduleByMonth", NS)
    assert by_month.findtext("t:DaysOfMonth/t:Day", namespaces=NS) == "28"
    assert len(by_month.find("t:Months", NS)) == 12


def test_task_xml_escapes_job_name():
    job = job_with()
    job.name = 'A & <B> "C"'
    task = parse_task(windows.render_task_xml(job, date(2026, 1, 1), user=""))
    assert task.findtext("t:RegistrationInfo/t:Description", namespaces=NS) == \
        'YABackup job: A & <B> "C"'


def test_task_command_from_source_uses_pythonw(tmp_path, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    python = tmp_path / "python.exe"
    python.write_text("")
    (tmp_path / "pythonw.exe").write_text("")
    monkeypatch.setattr(sys, "executable", str(python))
    program, prefix, working_dir = windows.task_command()
    assert program == str(tmp_path / "pythonw.exe")
    assert prefix == ["-m", "yabackup"]
    assert working_dir == system.package_root()


def test_schtasks_calls(monkeypatch, as_platform):
    as_platform("windows")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs.get("creationflags")))
        if argv[1] == "/Create":
            xml_file = argv[argv.index("/XML") + 1]
            raw = Path(xml_file).read_bytes()
            assert raw[:2] in (b"\xff\xfe", b"\xfe\xff")  # UTF-16 with BOM
            assert "<CalendarTrigger>" in raw.decode("utf-16")
        if argv[1] == "/Query":
            return subprocess.CompletedProcess(
                argv, 0,
                '"HostName","TaskName","Next Run Time","Status"\r\n'
                '"PC","\\YABackup\\j1","19/12/2026 02:00:00","Ready"\r\n', "")
        return subprocess.CompletedProcess(argv, 0, "SUCCESS", "")

    monkeypatch.setattr(windows.subprocess, "run", fake_run)
    scheduler = TaskSchedulerScheduler()
    scheduler.dry_run = False
    job = job_with()
    scheduler.apply(job)
    assert calls[0][0][:2] == ["schtasks", "/Create"]
    assert calls[0][0][-3:] == ["/TN", "YABackup\\j1", "/F"]
    assert calls[0][1] == system.CREATE_NO_WINDOW
    assert scheduler.next_run(job) == "19/12/2026 02:00:00"
    job.schedule.enabled = False
    scheduler.apply(job)
    assert calls[-1][0] == ["schtasks", "/Delete", "/TN", "YABackup\\j1", "/F"]


def test_schtasks_error_is_reported(monkeypatch):
    monkeypatch.setattr(
        windows.subprocess, "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "ERROR: bad XML"),
    )
    scheduler = TaskSchedulerScheduler()
    scheduler.dry_run = False
    with pytest.raises(SchedulerError, match="bad XML"):
        scheduler.install(job_with())


def test_parse_next_run_handles_missing_values():
    assert windows.parse_next_run("") == ""
    assert windows.parse_next_run('"Next Run Time"\r\n"N/A"\r\n') == ""
