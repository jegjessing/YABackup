"""Run a complete backup job: backup, retention, optional check, history.

Shared by the GUI (in a worker thread) and the headless `run-job` command
used by systemd timers.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from yabackup.history import HistoryStore, RunRecord, RunStatus, now_iso
from yabackup.models import BackupJob
from yabackup.restic.client import CancelToken, ResticClient
from yabackup.restic.parser import Event, last_summary
from yabackup.restic.process import EXIT_LOCKED, ResticCommandError
from yabackup.secrets import SecretError

StageCallback = Callable[[str], None]

# How long the steps after a backup wait for a repository that another backup
# (for example a long first backup of another job) is using.
LOCK_WAIT = "10m"


@dataclass
class JobContext:
    client: ResticClient
    history: HistoryStore
    trigger: str = "manual"


def run_backup_job(
    job: BackupJob,
    context: JobContext,
    on_event: Callable[[Event], None] | None = None,
    on_stage: StageCallback | None = None,
    cancel: CancelToken | None = None,
) -> RunRecord:
    cancel = cancel or CancelToken()
    record = RunRecord(job.id, job.name, "backup", now_iso(), trigger=context.trigger)
    stage = on_stage or (lambda _text: None)
    try:
        stage("Backing up")
        result = context.client.backup(job, on_event=on_event, cancel=cancel)
        summary = last_summary(result.stdout)
        record.summary = summary
        record.snapshot_id = summary.get("snapshot_id", "")
        if result.partial:
            record.status = RunStatus.WARNING
            record.message = result.error_message()
    except ResticCommandError as exc:
        _fail(record, exc.result.cancelled, str(exc))
    except (SecretError, ValueError, OSError) as exc:
        _fail(record, False, str(exc))
    else:
        _after_backup_safely(job, context.client, cancel, stage, record)
    record.finished = now_iso()
    context.history.append(record)
    return record


def _after_backup_safely(
    job: BackupJob,
    client: ResticClient,
    cancel: CancelToken,
    stage: StageCallback,
    record: RunRecord,
) -> None:
    """Retention and check after a saved backup: a problem here is a warning.

    The snapshot is already safe, so the run must not be reported as failed.
    """
    try:
        _after_backup(job, client, cancel, stage)
    except ResticCommandError as exc:
        if exc.result.cancelled:
            _warn(record, "Backup saved. The clean-up after it was cancelled.")
        elif exc.result.exit_code == EXIT_LOCKED:
            _warn(record, "Backup saved. Removing old snapshots was skipped because another "
                          "backup was using the repository. "
                          "It will be tried again on the next run.")
        else:
            _warn(record, f"Backup saved. The clean-up after it failed: {exc}")
    except (SecretError, ValueError, OSError) as exc:
        _warn(record, f"Backup saved. The clean-up after it failed: {exc}")


def _warn(record: RunRecord, message: str) -> None:
    record.status = RunStatus.WARNING
    record.message = f"{message}\n\n{record.message}" if record.message else message


def _after_backup(
    job: BackupJob,
    client: ResticClient,
    cancel: CancelToken,
    stage: StageCallback,
) -> None:
    if job.retention.enabled and job.retention.has_rules and not cancel.cancelled:
        stage("Applying retention policy" + (" and pruning" if job.retention.prune else ""))
        client.apply_retention(job.retention, tag=job.job_tag, cancel=cancel,
                               retry_lock=LOCK_WAIT)
    if job.check_after_backup and not cancel.cancelled:
        stage("Checking repository")
        client.check(cancel=cancel, retry_lock=LOCK_WAIT)


def _fail(record: RunRecord, cancelled: bool, message: str) -> None:
    record.status = RunStatus.CANCELLED if cancelled else RunStatus.FAILED
    record.message = message
