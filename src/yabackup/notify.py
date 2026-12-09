"""Desktop notifications for headless (timer) runs."""

from __future__ import annotations

import shutil
import subprocess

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


def send_desktop_notification(record: RunRecord) -> None:
    binary = shutil.which("notify-send")
    if not binary:
        return
    title, body = describe(record)
    urgency = "critical" if record.status == RunStatus.FAILED else "normal"
    subprocess.run(
        [binary, "--app-name=YABackup", f"--urgency={urgency}", title, body],
        check=False,
        timeout=10,
    )
