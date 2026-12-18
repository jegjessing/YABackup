"""macOS: schedule jobs with launchd LaunchAgents.

Each scheduled job gets ~/Library/LaunchAgents/com.yabackup.job.<id>.plist,
loaded into the user's GUI domain with `launchctl bootstrap gui/<uid>`.

launchd differs from systemd timers in two ways (see `man launchd.plist`):

* StartCalendarInterval runs a job missed while the Mac was *asleep* when it
  wakes (several missed runs are coalesced into one), but not one missed while
  it was *off*. When "catch up on missed runs" is on, the agent therefore also
  has RunAtLoad, so it starts at every login, and `run-job --due-since` exits
  at once unless a scheduled time has passed since the last scheduled run.
* launchd has no randomized delay; `run-job --random-delay` sleeps instead.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from yabackup import paths, system
from yabackup.models import BackupJob
from yabackup.scheduler.base import Scheduler, SchedulerError, forwarded_environment
from yabackup.scheduler.calendar import format_next, next_run

LABEL_PREFIX = "com.yabackup.job."


def label(job: BackupJob) -> str:
    return f"{LABEL_PREFIX}{job.id}"


def job_log_path(job: BackupJob) -> Path:
    return paths.data_dir() / "logs" / f"job-{job.id}.log"


def calendar_intervals(job: BackupJob) -> list[dict[str, int]]:
    """StartCalendarInterval entries (launchd Weekday: 0 = Sunday)."""
    schedule = job.schedule
    minute = schedule.minute
    match schedule.frequency:
        case "hourly":
            return [{"Minute": minute}]
        case "weekly":
            return [
                {"Weekday": (day + 1) % 7, "Hour": schedule.hour, "Minute": minute}
                for day in sorted(set(schedule.weekdays))
            ]
        case "monthly":
            return [{"Day": schedule.day_of_month, "Hour": schedule.hour, "Minute": minute}]
        case _:  # daily, every N hours
            return [{"Hour": hour, "Minute": minute} for hour in schedule.run_hours()]


def run_arguments(job: BackupJob, installed_at: str) -> list[str]:
    arguments = [*system.self_command(), "run-job", job.id]
    if job.schedule.randomized_delay_minutes > 0:
        arguments += ["--random-delay", str(job.schedule.randomized_delay_minutes)]
    if job.schedule.persistent:
        arguments += ["--due-since", installed_at]
    return arguments


def render_plist(job: BackupJob, installed_at: str | None = None) -> dict:
    installed_at = installed_at or datetime.now().astimezone().isoformat(timespec="seconds")
    log_file = str(job_log_path(job))
    plist: dict = {
        "Label": label(job),
        "ProgramArguments": run_arguments(job, installed_at),
        "StartCalendarInterval": calendar_intervals(job),
        "RunAtLoad": job.schedule.persistent,
        "StandardOutPath": log_file,
        "StandardErrorPath": log_file,
        "Nice": 10,
        "LowPriorityIO": True,
    }
    env = forwarded_environment()
    if env:
        plist["EnvironmentVariables"] = env
    return plist


class LaunchdScheduler(Scheduler):
    backend_name = "launchd agents"

    def __init__(
        self, agents_dir: Path | None = None, dry_run: bool = False, uid: int | None = None
    ) -> None:
        self.agents_dir = agents_dir or paths.launch_agents_dir()
        self.dry_run = dry_run or shutil.which("launchctl") is None
        self.uid = uid if uid is not None else (os.getuid() if hasattr(os, "getuid") else 0)

    @property
    def available(self) -> bool:
        return shutil.which("launchctl") is not None

    @property
    def domain(self) -> str:
        return f"gui/{self.uid}"

    def plist_path(self, job: BackupJob) -> Path:
        return self.agents_dir / f"{label(job)}.plist"

    def _launchctl(self, *args: str) -> subprocess.CompletedProcess:
        if self.dry_run:
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.run(
            ["launchctl", *args], capture_output=True, text=True, check=False, timeout=30
        )

    def install(self, job: BackupJob) -> None:
        self.check_supported(job)
        path = self.plist_path(job)
        self.agents_dir.mkdir(parents=True, exist_ok=True)
        job_log_path(job).parent.mkdir(parents=True, exist_ok=True)
        # Unload the old definition first; bootstrap refuses a loaded label.
        self._launchctl("bootout", f"{self.domain}/{label(job)}")
        path.write_bytes(plistlib.dumps(render_plist(job)))
        result = self._launchctl("bootstrap", self.domain, str(path))
        for _attempt in range(5):  # bootout finishes asynchronously
            if result.returncode == 0:
                return
            time.sleep(0.5)
            result = self._launchctl("bootstrap", self.domain, str(path))
        raise SchedulerError(
            result.stderr.strip() or f"launchctl bootstrap {path.name} failed"
        )

    def remove(self, job: BackupJob) -> None:
        path = self.plist_path(job)
        if not path.exists():
            return
        self._launchctl("bootout", f"{self.domain}/{label(job)}")
        path.unlink(missing_ok=True)

    def next_run(self, job: BackupJob) -> str:
        if not job.schedule.enabled or not self.plist_path(job).exists():
            return ""
        return format_next(next_run(job.schedule, datetime.now()))
