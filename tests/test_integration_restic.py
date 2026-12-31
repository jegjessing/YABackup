"""End-to-end tests against a real restic binary and a local repository."""

import os
import subprocess
import time

import pytest

from yabackup.history import HistoryStore, RunStatus
from yabackup.jobs import JobContext, run_backup_job
from yabackup.models import RetentionPolicy
from yabackup.restic import commands
from yabackup.restic.client import CancelToken, ResticClient, RestoreRequest
from yabackup.restic.parser import Excluded, Summary, Verbose
from yabackup.restic.process import EXIT_LOCKED, ResticCommandError
from yabackup.restic.snapshot_paths import to_snapshot
from yabackup.secrets import PASSWORD_FIELD


@pytest.fixture
def client(restic_binary, local_repository, secrets, tmp_path):
    client = ResticClient(restic_binary, local_repository, secrets, str(tmp_path / "cache"))
    client.init()
    return client


def test_backup_browse_restore(client, backup_job, source_tree, tmp_path):
    history = HistoryStore(tmp_path / "history.jsonl")
    events = []
    record = run_backup_job(backup_job, JobContext(client, history), on_event=events.append)

    assert record.status == RunStatus.SUCCESS, record.message
    assert record.snapshot_id
    assert history.last_run(backup_job.id).snapshot_id == record.snapshot_id

    snapshots = client.snapshots(tag=backup_job.job_tag)
    assert len(snapshots) == 1
    assert snapshots[0].user_tags == ["laptop"]

    names = [n.name for n in client.list_directory(snapshots[0].id, str(source_tree))]
    assert names == ["docs", "photo.jpg"]  # *.tmp was excluded

    target = tmp_path / "restore"
    client.restore(
        RestoreRequest(snapshots[0].id, str(target), [str(source_tree / "docs")])
    )
    # Inside the target the snapshot path is recreated (/C/Users/... on Windows).
    inside = target / to_snapshot(str(source_tree)).lstrip("/")
    assert (inside / "docs" / "report.txt").read_text() == "quarterly numbers\n"
    assert not (inside / "photo.jpg").exists()


def test_retention_keeps_last_n(client, backup_job, source_tree, tmp_path):
    history = HistoryStore(tmp_path / "history.jsonl")
    for index in range(3):
        (source_tree / f"new{index}.txt").write_text(str(index))
        run_backup_job(backup_job, JobContext(client, history))

    policy = RetentionPolicy(keep_last=1, keep_daily=0, keep_weekly=0, keep_monthly=0)
    preview = client.forget_preview(policy, tag=backup_job.job_tag)
    assert sum(len(g.remove) for g in preview) == 2

    client.apply_retention(policy, tag=backup_job.job_tag)
    assert len(client.snapshots()) == 1
    client.check()


def test_wrong_password_fails_cleanly(client, backup_job, secrets, local_repository, tmp_path):
    secrets.set(local_repository.id, PASSWORD_FIELD, "wrong")
    record = run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))
    assert record.status == RunStatus.FAILED
    assert "password" in record.message.lower()


def test_missing_source_is_failure(client, backup_job, tmp_path):
    backup_job.sources = [str(tmp_path / "does-not-exist")]
    record = run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))
    assert record.status == RunStatus.FAILED


def test_cancel_before_start(client, backup_job, tmp_path):
    token = CancelToken()
    token.cancel()
    record = run_backup_job(
        backup_job, JobContext(client, HistoryStore(tmp_path / "h")), cancel=token
    )
    assert record.status == RunStatus.CANCELLED


def test_stats_and_connection(client, backup_job, tmp_path):
    run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))
    assert client.test_connection().ok
    assert client.stats()["snapshots_count"] == 1


def test_progress_events_streamed(client, source_tree, backup_job, tmp_path):
    big = source_tree / "big.bin"
    big.write_bytes(b"\0" * (4 * 1024 * 1024))
    events = []
    run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")),
                   on_event=events.append)
    summaries = [e for e in events if isinstance(e, Summary)]
    assert summaries and summaries[-1].data["total_files_processed"] == 3  # *.tmp excluded


def test_init_twice_fails(client):
    with pytest.raises(ResticCommandError):
        client.init()


def test_dry_run_reports_files_and_writes_nothing(client, backup_job, source_tree):
    events = []
    result = client.backup(backup_job, on_event=events.append, dry_run=True)
    assert result.ok

    actions = {e.item: e.action for e in events if isinstance(e, Verbose)}
    assert actions[str(source_tree / "docs" / "report.txt")] == "new"
    assert actions[str(source_tree / "photo.jpg")] == "new"
    excluded = [e.item for e in events if isinstance(e, Excluded)]
    assert excluded == [str(source_tree / "skip.tmp")]
    assert client.snapshots() == []
    assert "verbose_status" not in result.stdout  # per-file lines are not buffered


def test_real_restic_accepts_retry_lock(client, backup_job, tmp_path):
    run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))
    policy = RetentionPolicy(keep_last=1, keep_daily=0, keep_weekly=0, keep_monthly=0)
    assert client.apply_retention(policy, tag=backup_job.job_tag, retry_lock="5s").ok
    assert client.check(retry_lock="5s").ok


def test_unticked_paths_with_odd_names_are_skipped(client, backup_job, source_tree):
    from yabackup import selection

    odd = source_tree / "x[1]"  # '[' is a glob character, also allowed on Windows
    odd.mkdir()
    (odd / "a.txt").write_text("a")
    sibling = source_tree / "x1"  # what an unescaped [1] would match instead
    sibling.mkdir()
    (sibling / "b.txt").write_text("b")
    backup_job.excludes += [selection.escape(str(odd)),
                            selection.escape(str(source_tree / "photo.jpg"))]
    events = []
    assert client.backup(backup_job, on_event=events.append, dry_run=True).ok

    excluded = {e.item for e in events if isinstance(e, Excluded)}
    assert str(odd) in excluded
    assert str(source_tree / "photo.jpg") in excluded
    backed_up = {e.item for e in events if isinstance(e, Verbose)}
    assert str(sibling / "b.txt") in backed_up
    assert str(source_tree / "docs" / "report.txt") in backed_up


def test_retention_preview_works_while_repository_is_locked(client, backup_job, tmp_path):
    run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))
    policy = RetentionPolicy(keep_last=1, keep_daily=0, keep_weekly=0, keep_monthly=0)
    env = {**os.environ, **commands.repository_environment(client.repository, client.secrets)}
    # A backup waiting for more input on stdin holds its lock until we let it finish.
    holder = subprocess.Popen([client.binary, "backup", "--stdin"], env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        locks = tmp_path / "repo" / "locks"
        deadline = time.monotonic() + 30
        while not any(locks.iterdir()) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert any(locks.iterdir())

        assert client.forget_preview(policy, tag=backup_job.job_tag)
        with pytest.raises(ResticCommandError) as failure:
            client.apply_retention(policy, tag=backup_job.job_tag)
        assert failure.value.result.exit_code == EXIT_LOCKED
    finally:
        holder.communicate(b"done", timeout=30)
