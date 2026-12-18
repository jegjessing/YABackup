"""Desktop notifications for headless (scheduled) runs.

The GUI uses its tray icon instead. Linux: notify-send. macOS: osascript
`display notification`. Windows: none (see send_desktop_notification).
"""

from __future__ import annotations

import logging
import shutil
import subprocess

from yabackup import system
from yabackup.format import format_bytes
from yabackup.history import RunRecord, RunStatus


def describe(record: RunRecord) -> tuple[str, str]:
    title = {
        RunStatus.SUCCESS: f"Backup '{record.job_name}' finished",
        RunStatus.WARNING: f"Backup '{record.job_name}' finished with warnings",
        RunStatus.FAILED: f"Backup '{record.job_name}' failed",
        RunStatus.CANCELLED: f"Backup '{record.job_name}' cancelled",
    }[record.status]
    body = record.message.splitlines()[0] if record.message else ""
    if not body and record.summary:
        added = format_bytes(record.summary.get("data_added", 0))
        files = record.summary.get("total_files_processed", 0)
        body = f"{files} files processed, {added} added."
    return title, body


log = logging.getLogger(__name__)

# Title and body arrive as arguments, never spliced into the script text, so
# quotes or backslashes in a job name cannot break (or inject into) it.
OSASCRIPT = """on run argv
display notification (item 2 of argv) with title (item 1 of argv)
end run"""


def notification_command(record: RunRecord) -> list[str] | None:
    """The command that shows the notification on this OS, or None."""
    title, body = describe(record)
    if system.IS_MACOS:
        binary = shutil.which("osascript")
        return [binary, "-e", OSASCRIPT, title, body] if binary else None
    if system.IS_WINDOWS:
        # A toast from a headless process needs a registered AppUserModelID
        # (a Start-menu shortcut) or borrowing PowerShell's, through WinRT
        # calls that differ between Windows versions. That is not reliable
        # enough, so scheduled runs on Windows are reported in History only.
        return None
    binary = shutil.which("notify-send")
    if not binary:
        return None
    urgency = "critical" if record.status == RunStatus.FAILED else "normal"
    return [binary, "--app-name=YABackup", f"--urgency={urgency}", title, body]


def send_desktop_notification(record: RunRecord) -> None:
    command = notification_command(record)
    if not command:
        return
    try:
        subprocess.run(command, check=False, timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("desktop notification failed: %s", exc)
