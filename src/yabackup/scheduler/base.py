"""The interface every scheduler backend implements."""

from __future__ import annotations

import os

from yabackup import system
from yabackup.models import BackupJob, Frequency


class SchedulerError(RuntimeError):
    pass


class Scheduler:
    """Installs a job's schedule into the operating system's scheduler.

    Jobs then run headless (`yabackup run-job <id>`) even when the GUI is
    closed.
    """

    #: shown in the job dialog, e.g. "systemd user timers"
    backend_name = ""
    #: whether raw systemd OnCalendar expressions can be used
    supports_custom = False

    @property
    def available(self) -> bool:
        raise NotImplementedError

    def apply(self, job: BackupJob) -> None:
        """Install, update or remove the schedule to match the job."""
        if job.schedule.enabled:
            self.install(job)
        else:
            self.remove(job)

    def install(self, job: BackupJob) -> None:
        raise NotImplementedError

    def remove(self, job: BackupJob) -> None:
        raise NotImplementedError

    def next_run(self, job: BackupJob) -> str:
        """Human readable next run time, or '' when not scheduled/unknown."""
        raise NotImplementedError

    def check_supported(self, job: BackupJob) -> None:
        if job.schedule.frequency == Frequency.CUSTOM and not self.supports_custom:
            raise SchedulerError(
                "This job uses a custom systemd schedule expression, which only works "
                "on Linux. Edit the job and choose a schedule on the Schedule tab."
            )


def forwarded_environment() -> dict[str, str]:
    """Environment a scheduled run needs to find the same YABackup and config."""
    env: dict[str, str] = {}
    if not system.is_frozen():
        env["PYTHONPATH"] = system.package_root()
    for name in ("YABACKUP_CONFIG_DIR", "YABACKUP_DATA_DIR"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env
