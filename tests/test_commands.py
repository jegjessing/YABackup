import pytest

from yabackup.models import BackupJob, Compression, Repository, RetentionPolicy
from yabackup.restic import commands


def test_backup_args_tags_excludes_and_sources():
    job = BackupJob(
        "Docs", "r", sources=["/home/a", "-weird"], excludes=["*.tmp", " "],
        exclude_if_present=[".nobackup"], one_file_system=True,
        exclude_larger_than="1G", tags=["laptop"], id="abc",
    )
    assert commands.backup_args(job) == [
        "backup", "--tag", "yabackup-job:abc", "--tag", "laptop",
        "--exclude", "*.tmp", "--exclude-if-present", ".nobackup",
        "--exclude-caches", "--one-file-system", "--exclude-larger-than", "1G",
        "--", "/home/a", "-weird",
    ]


def test_unticked_path_is_passed_escaped(monkeypatch):
    from yabackup import selection, system

    monkeypatch.setattr(system, "IS_WINDOWS", False)
    job = BackupJob("Docs", "r", sources=["/a"], excludes=[selection.escape("/a/x[1]")],
                    exclude_caches=False)
    assert commands.backup_args(job)[-4:] == ["--exclude", "/a/x\\[1\\]", "--", "/a"]


def test_backup_without_sources_is_rejected():
    with pytest.raises(ValueError):
        commands.backup_args(BackupJob("x", "r"))


def test_forget_args_and_prune():
    policy = RetentionPolicy(keep_last=3, keep_daily=7, keep_weekly=0, keep_monthly=0,
                             keep_within="2y", prune=True)
    assert commands.forget_args(policy, tag="t") == [
        "forget", "--keep-last", "3", "--keep-daily", "7", "--keep-within", "2y",
        "--tag", "t", "--prune",
    ]
    assert commands.forget_args(policy, dry_run=True)[-2:] == ["--dry-run", "--no-lock"]
    assert "--no-lock" not in commands.forget_args(policy)


def test_forget_refuses_empty_policy():
    empty = RetentionPolicy(keep_daily=0, keep_weekly=0, keep_monthly=0)
    with pytest.raises(ValueError):
        commands.forget_args(empty)


def test_global_options():
    repo = Repository("r", compression=Compression.MAX, upload_limit_kib=500)
    assert commands.global_options(repo, "/c") == [
        "--json", "--compression", "max", "--limit-upload", "500", "--cache-dir", "/c",
    ]


def test_restore_args():
    assert commands.restore_args("abc", "/tmp/t", ["/a b"], overwrite="never", verify=True) == [
        "restore", "abc", "--target", "/tmp/t", "--overwrite", "never",
        "--include", "/a b", "--verify",
    ]


def test_scrubbed_environment_drops_restic_variables():
    env = commands.scrubbed_environment({"RESTIC_PASSWORD": "x", "HOME": "/h"})
    assert env == {"HOME": "/h"}


def test_backup_dry_run_args():
    args = commands.backup_args(BackupJob("Docs", "r", sources=["/a"], id="abc"), dry_run=True)
    assert args[:3] == ["backup", "--dry-run", "-vv"]
    assert args[-2:] == ["--", "/a"]


def test_retry_lock_for_steps_after_backup():
    policy = RetentionPolicy(keep_last=3, keep_daily=0, keep_weekly=0, keep_monthly=0)
    assert commands.forget_args(policy, retry_lock="10m")[-2:] == ["--retry-lock", "10m"]
    assert commands.check_args(retry_lock="10m") == ["check", "--retry-lock", "10m"]
    assert "--retry-lock" not in commands.forget_args(policy)
