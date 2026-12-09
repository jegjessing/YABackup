"""Schedule jobs with systemd user timers so backups run without the GUI.

Each scheduled job gets `yabackup-<job id>.service` + `.timer` in
~/.config/systemd/user. The service runs `python -m yabackup run-job <id>`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yabackup
from yabackup import paths
from yabackup.models import BackupJob

CALENDAR_PRESETS = {
    "Hourly": "hourly",
    "Every 6 hours": "*-*-* 00/6:00:00",
    "Daily at 02:00": "*-*-* 02:00:00",
    "Daily at 12:30": "*-*-* 12:30:00",
    "Weekly (Monday 03:00)": "Mon *-*-* 03:00:00",
    "Monthly (1st, 04:00)": "*-*-01 04:00:00",
}


class SchedulerError(RuntimeError):
    pass


@dataclass
class UnitFiles:
    service_name: str
    timer_name: str
    service: str
    timer: str


def unit_base(job: BackupJob) -> str:
    return f"yabackup-{job.id}"


def _quote(arg: str) -> str:
    """Quote an argument for a systemd ExecStart line."""
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{escaped}"'


def render_units(job: BackupJob, python: str | None = None) -> UnitFiles:
    python = python or sys.executable
    package_root = str(Path(yabackup.__file__).resolve().parent.parent)
    exec_start = " ".join(_quote(a) for a in [python, "-m", "yabackup", "run-job", job.id])
    environment = [f'Environment="PYTHONPATH={package_root}"']
    for name in ("YABACKUP_CONFIG_DIR", "YABACKUP_DATA_DIR"):
        if os.environ.get(name):
            environment.append(f'Environment="{name}={os.environ[name]}"')
    env_lines = "\n".join(environment)
    service = f"""[Unit]
Description=YABackup job: {job.name}
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
{env_lines}
ExecStart={exec_start}
Nice=10
IOSchedulingClass=idle
"""
    delay = job.schedule.randomized_delay_minutes
    timer = f"""[Unit]
Description=YABackup schedule: {job.name}

[Timer]
OnCalendar={job.schedule.on_calendar}
Persistent={"true" if job.schedule.persistent else "false"}
{f"RandomizedDelaySec={delay * 60}" if delay > 0 else ""}
[Install]
WantedBy=timers.target
"""
    base = unit_base(job)
    return UnitFiles(f"{base}.service", f"{base}.timer", service, timer)


class SystemdScheduler:
    def __init__(self, unit_dir: Path | None = None, dry_run: bool = False) -> None:
        self.unit_dir = unit_dir or paths.systemd_user_dir()
        self.dry_run = dry_run or shutil.which("systemctl") is None

    @property
    def available(self) -> bool:
        return shutil.which("systemctl") is not None

    def _systemctl(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        if self.dry_run:
            return subprocess.CompletedProcess(args, 0, "", "")
        result = subprocess.run(
            ["systemctl", "--user", *args], capture_output=True, text=True, check=False
        )
        if check and result.returncode != 0:
            raise SchedulerError(result.stderr.strip() or f"systemctl {' '.join(args)} failed")
        return result

    def apply(self, job: BackupJob) -> None:
        """Install, update or remove the timer to match the job's schedule."""
        if job.schedule.enabled:
            self.install(job)
        else:
            self.remove(job)

    def install(self, job: BackupJob) -> None:
        validate_calendar(job.schedule.on_calendar)
        units = render_units(job)
        self.unit_dir.mkdir(parents=True, exist_ok=True)
        (self.unit_dir / units.service_name).write_text(units.service, encoding="utf-8")
        (self.unit_dir / units.timer_name).write_text(units.timer, encoding="utf-8")
        self._systemctl("daemon-reload")
        self._systemctl("enable", "--now", units.timer_name)
        # Restart so a changed OnCalendar takes effect immediately.
        self._systemctl("restart", units.timer_name)

    def remove(self, job: BackupJob) -> None:
        base = unit_base(job)
        timer = self.unit_dir / f"{base}.timer"
        service = self.unit_dir / f"{base}.service"
        if not timer.exists() and not service.exists():
            return
        self._systemctl("disable", "--now", f"{base}.timer", check=False)
        timer.unlink(missing_ok=True)
        service.unlink(missing_ok=True)
        self._systemctl("daemon-reload")

    def next_run(self, job: BackupJob) -> str:
        """Human readable next elapse time, or '' when not scheduled."""
        if self.dry_run or not job.schedule.enabled:
            return ""
        result = self._systemctl(
            "show", f"{unit_base(job)}.timer", "--property=NextElapseUSecRealtime",
            "--value", check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""


def validate_calendar(expression: str) -> str:
    """Validate an OnCalendar expression; return the next elapse description."""
    expression = expression.strip()
    if not expression:
        raise SchedulerError("Schedule expression is empty.")
    if "\n" in expression:
        raise SchedulerError("Schedule expression must be a single line.")
    analyzer = shutil.which("systemd-analyze")
    if not analyzer:
        return ""
    result = subprocess.run(
        [analyzer, "calendar", expression], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SchedulerError(result.stderr.strip() or "Invalid schedule expression.")
    for line in result.stdout.splitlines():
        if "Next elapse" in line:
            return line.split(":", 1)[1].strip()
    return ""
