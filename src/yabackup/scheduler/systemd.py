"""Linux: schedule jobs with systemd user timers.

Each scheduled job gets `yabackup-<job id>.service` + `.timer` in
~/.config/systemd/user. The service runs `yabackup run-job <id>`.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from yabackup import paths, system
from yabackup.models import BackupJob
from yabackup.scheduler.base import Scheduler, SchedulerError, forwarded_environment
from yabackup.scheduler.calendar import to_on_calendar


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


def render_units(job: BackupJob, command: list[str] | None = None) -> UnitFiles:
    command = command or system.self_command()
    exec_start = " ".join(_quote(a) for a in [*command, "run-job", job.id])
    env_lines = "\n".join(
        f'Environment="{name}={value}"' for name, value in forwarded_environment().items()
    )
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
OnCalendar={to_on_calendar(job.schedule)}
Persistent={"true" if job.schedule.persistent else "false"}
{f"RandomizedDelaySec={delay * 60}" if delay > 0 else ""}
[Install]
WantedBy=timers.target
"""
    base = unit_base(job)
    return UnitFiles(f"{base}.service", f"{base}.timer", service, timer)


class SystemdScheduler(Scheduler):
    backend_name = "systemd user timers"
    supports_custom = True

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

    def install(self, job: BackupJob) -> None:
        validate_calendar(to_on_calendar(job.schedule))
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
