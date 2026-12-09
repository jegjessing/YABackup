"""How a job run is reported when steps after the backup go wrong."""

from yabackup.history import HistoryStore, RunStatus
from yabackup.jobs import LOCK_WAIT, JobContext, run_backup_job
from yabackup.models import BackupJob, RetentionPolicy
from yabackup.restic.process import (
    EXIT_LOCKED,
    EXIT_PARTIAL,
    ResticCommandError,
    Result,
)

SUMMARY = '{"message_type":"summary","snapshot_id":"abc123","total_files_processed":5}\n'


class FakeClient:
    def __init__(self, backup_exit=0, retention_error=None):
        self.backup_exit = backup_exit
        self.retention_error = retention_error
        self.retention_calls = []

    def backup(self, job, on_event=None, cancel=None):
        return Result(self.backup_exit, SUMMARY, "")

    def apply_retention(self, policy, tag=None, cancel=None, retry_lock=""):
        self.retention_calls.append(retry_lock)
        if self.retention_error:
            raise self.retention_error
        return Result(0, "", "")


def _job():
    return BackupJob("Docs", "r", sources=["/x"], retention=RetentionPolicy(enabled=True))


def _run(client, tmp_path):
    return run_backup_job(_job(), JobContext(client, HistoryStore(tmp_path / "h.jsonl")))


def test_locked_cleanup_is_a_warning_and_keeps_the_snapshot(tmp_path):
    locked = ResticCommandError(Result(EXIT_LOCKED, "", "repository is already locked"))
    client = FakeClient(retention_error=locked)
    record = _run(client, tmp_path)

    assert record.status == RunStatus.WARNING
    assert record.snapshot_id == "abc123"
    assert record.message.startswith("Backup saved. Removing old snapshots was skipped")
    assert client.retention_calls == [LOCK_WAIT]  # it waited for the lock first


def test_other_cleanup_errors_are_warnings_too(tmp_path):
    broken = ResticCommandError(Result(1, "", "Fatal: something broke"))
    record = _run(FakeClient(retention_error=broken), tmp_path)
    assert record.status == RunStatus.WARNING
    assert "clean-up after it failed" in record.message


def test_partial_backup_and_cleanup_warning_keep_both_messages(tmp_path):
    locked = ResticCommandError(Result(EXIT_LOCKED, "", "locked"))
    record = _run(FakeClient(backup_exit=EXIT_PARTIAL, retention_error=locked), tmp_path)
    assert record.status == RunStatus.WARNING
    assert "Removing old snapshots was skipped" in record.message
    assert "some files could not be read" in record.message


def test_clean_run_is_success(tmp_path):
    record = _run(FakeClient(), tmp_path)
    assert record.status == RunStatus.SUCCESS and record.message == ""
