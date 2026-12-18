"""Schedule backup jobs with the operating system's own scheduler.

Linux: systemd user timers. macOS: launchd LaunchAgents. Windows: Task
Scheduler. Each scheduled run starts `yabackup run-job <id>` headless.
"""

from __future__ import annotations

from yabackup import system
from yabackup.scheduler.base import Scheduler, SchedulerError
from yabackup.scheduler.launchd import LaunchdScheduler
from yabackup.scheduler.systemd import SystemdScheduler, render_units, validate_calendar
from yabackup.scheduler.windows import TaskSchedulerScheduler

__all__ = [
    "LaunchdScheduler",
    "Scheduler",
    "SchedulerError",
    "SystemdScheduler",
    "TaskSchedulerScheduler",
    "default_scheduler",
    "render_units",
    "validate_calendar",
]


def default_scheduler() -> Scheduler:
    """The scheduler backend for this operating system."""
    if system.IS_WINDOWS:
        return TaskSchedulerScheduler()
    if system.IS_MACOS:
        return LaunchdScheduler()
    return SystemdScheduler()
