"""Windows: schedule jobs with Task Scheduler (schtasks.exe and task XML).

Each scheduled job becomes the task \\YABackup\\<job id>. The task XML follows
the Task Scheduler schema
(https://learn.microsoft.com/en-us/windows/win32/taskschd/task-scheduler-schema):

* a CalendarTrigger (ScheduleByDay / ScheduleByWeek / ScheduleByMonth; hourly
  and every-N-hours schedules are a daily trigger with a Repetition),
  RandomDelay for the random delay;
* StartWhenAvailable for "catch up on missed runs";
* LogonType InteractiveToken: runs only while the user is logged on, so no
  password is stored;
* DisallowStartIfOnBatteries / StopIfGoingOnBatteries false, so laptops back
  up on battery too, and ExecutionTimeLimit PT0S (no time limit).
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from yabackup import system
from yabackup.models import BackupJob, Frequency
from yabackup.scheduler.base import Scheduler, SchedulerError

NAMESPACE = "http://schemas.microsoft.com/windows/2004/02/mit/task"
TASK_FOLDER = "YABackup"
DAY_ELEMENTS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH_ELEMENTS = ("January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December")


def task_name(job: BackupJob) -> str:
    return f"{TASK_FOLDER}\\{job.id}"


def task_command() -> tuple[str, list[str], str]:
    """(program, arguments before 'run-job', working directory) for the task.

    From source, pythonw.exe is used instead of python.exe so no console
    window opens, and the working directory is the folder holding the
    `yabackup` package (`python -m` puts it on sys.path; Task Scheduler cannot
    set PYTHONPATH).
    """
    command = system.self_command()
    if system.is_frozen():
        return command[0], command[1:], str(Path(command[0]).parent)
    program = Path(command[0])
    windowless = program.with_name("pythonw.exe")
    if program.name.lower() == "python.exe" and windowless.exists():
        program = windowless
    return str(program), command[1:], system.package_root()


def _sub(parent: ET.Element, tag: str, text: str | None = None) -> ET.Element:
    element = ET.SubElement(parent, tag)
    if text is not None:
        element.text = text
    return element


def _current_user() -> str:
    user = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    return f"{domain}\\{user}" if user and domain else user


def render_task_xml(
    job: BackupJob, start_date: date | None = None, user: str | None = None
) -> str:
    schedule = job.schedule
    start_date = start_date or date.today()
    user = _current_user() if user is None else user
    program, prefix, working_dir = task_command()

    task = ET.Element("Task", {"version": "1.3", "xmlns": NAMESPACE})

    info = _sub(task, "RegistrationInfo")
    _sub(info, "Author", "YABackup")
    _sub(info, "Description", f"YABackup job: {job.name}")
    _sub(info, "URI", f"\\{task_name(job)}")

    triggers = _sub(task, "Triggers")
    trigger = _sub(triggers, "CalendarTrigger")
    # Child order matters here (xs:sequence): StartBoundary, Repetition,
    # RandomDelay, then one ScheduleBy* element.
    first_hour = schedule.run_hours()[0]
    _sub(trigger, "StartBoundary",
         f"{start_date.isoformat()}T{first_hour:02d}:{schedule.minute:02d}:00")
    if schedule.frequency in (Frequency.HOURLY, Frequency.EVERY_N_HOURS):
        hours = 1 if schedule.frequency == Frequency.HOURLY else schedule.interval_hours
        repetition = _sub(trigger, "Repetition")
        _sub(repetition, "Interval", f"PT{hours}H")
        _sub(repetition, "Duration", "P1D")
        _sub(repetition, "StopAtDurationEnd", "false")
    if schedule.randomized_delay_minutes > 0:
        _sub(trigger, "RandomDelay", f"PT{schedule.randomized_delay_minutes}M")
    if schedule.frequency == Frequency.WEEKLY:
        by_week = _sub(trigger, "ScheduleByWeek")
        _sub(by_week, "WeeksInterval", "1")
        days = _sub(by_week, "DaysOfWeek")
        for day in sorted(set(schedule.weekdays)):
            _sub(days, DAY_ELEMENTS[day])
    elif schedule.frequency == Frequency.MONTHLY:
        by_month = _sub(trigger, "ScheduleByMonth")
        _sub(_sub(by_month, "DaysOfMonth"), "Day", str(schedule.day_of_month))
        months = _sub(by_month, "Months")
        for month in MONTH_ELEMENTS:
            _sub(months, month)
    else:
        _sub(_sub(trigger, "ScheduleByDay"), "DaysInterval", "1")

    principal = ET.SubElement(_sub(task, "Principals"), "Principal", {"id": "Author"})
    if user:
        _sub(principal, "UserId", user)
    _sub(principal, "LogonType", "InteractiveToken")
    _sub(principal, "RunLevel", "LeastPrivilege")

    settings = _sub(task, "Settings")
    _sub(settings, "MultipleInstancesPolicy", "IgnoreNew")
    _sub(settings, "DisallowStartIfOnBatteries", "false")
    _sub(settings, "StopIfGoingOnBatteries", "false")
    _sub(settings, "StartWhenAvailable", "true" if schedule.persistent else "false")
    _sub(settings, "ExecutionTimeLimit", "PT0S")
    _sub(settings, "Enabled", "true")
    _sub(settings, "Priority", "7")

    actions = _sub(task, "Actions")
    actions.set("Context", "Author")
    exec_ = _sub(actions, "Exec")
    _sub(exec_, "Command", program)
    _sub(exec_, "Arguments", subprocess.list2cmdline([*prefix, "run-job", job.id]))
    _sub(exec_, "WorkingDirectory", working_dir)

    ET.indent(task)
    body = ET.tostring(task, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-16"?>\n' + body + "\n"


class TaskSchedulerScheduler(Scheduler):
    backend_name = "Windows Task Scheduler"

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run or shutil.which("schtasks") is None

    @property
    def available(self) -> bool:
        return shutil.which("schtasks") is not None

    def _schtasks(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        if self.dry_run:
            return subprocess.CompletedProcess(args, 0, "", "")
        result = subprocess.run(
            ["schtasks", *args], capture_output=True, text=True, check=False, timeout=60,
            **system.no_window_kwargs(),
        )
        if check and result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            raise SchedulerError(message or f"schtasks {args[0]} failed")
        return result

    def install(self, job: BackupJob) -> None:
        self.check_supported(job)
        xml = render_task_xml(job)
        handle, name = tempfile.mkstemp(prefix="yabackup-task-", suffix=".xml")
        os.close(handle)
        path = Path(name)
        try:
            # UTF-16 with a byte order mark, as Task Scheduler itself exports.
            path.write_text(xml, encoding="utf-16")
            self._schtasks("/Create", "/XML", str(path), "/TN", task_name(job), "/F")
        finally:
            path.unlink(missing_ok=True)

    def remove(self, job: BackupJob) -> None:
        # Fails harmlessly when the task does not exist.
        self._schtasks("/Delete", "/TN", task_name(job), "/F", check=False)

    def next_run(self, job: BackupJob) -> str:
        if self.dry_run or not job.schedule.enabled:
            return ""
        result = self._schtasks("/Query", "/TN", task_name(job), "/V", "/FO", "CSV",
                                check=False)
        return parse_next_run(result.stdout) if result.returncode == 0 else ""


def parse_next_run(csv_text: str) -> str:
    """The 'Next Run Time' column of `schtasks /Query /V /FO CSV` output.

    The column title is localized on non-English Windows; then this gives ''.
    """
    rows = list(csv.DictReader(io.StringIO(csv_text.strip())))
    if not rows:
        return ""
    value = rows[0].get("Next Run Time", "") or ""
    return "" if value.strip().upper() in ("N/A", "") else value.strip()
