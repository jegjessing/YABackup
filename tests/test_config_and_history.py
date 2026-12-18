import sys

import pytest

from yabackup.config import Config, ConfigStore
from yabackup.history import HistoryStore, RunRecord, RunStatus
from yabackup.models import BackupJob, Repository, RetentionPolicy
from yabackup.restic.backends import BackendKind


def test_config_round_trip(tmp_path):
    store = ConfigStore(tmp_path / "c" / "config.json")
    repo = Repository("NAS", BackendKind.SFTP, {"host": "nas", "path": "/r"})
    job = BackupJob("Home", repo.id, sources=["/home"], retention=RetentionPolicy(enabled=True))
    config = Config()
    config.upsert_repository(repo)
    config.upsert_job(job)
    store.save(config)

    loaded = store.load()
    assert loaded.repository(repo.id) == repo
    assert loaded.job(job.id) == job
    if sys.platform != "win32":
        # Windows has no POSIX modes; there the config is private through the
        # user profile's ACL (%APPDATA% is readable by the user and admins only).
        assert (store.path.stat().st_mode & 0o777) == 0o600


def test_config_ignores_unknown_keys(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"repositories":[{"name":"x","future":1}],"jobs":[],"settings":{}}')
    assert ConfigStore(path).load().repositories[0].name == "x"


def test_cannot_remove_repository_in_use():
    config = Config()
    repo = Repository("r")
    config.upsert_repository(repo)
    config.upsert_job(BackupJob("j", repo.id))
    with pytest.raises(ValueError):
        config.remove_repository(repo.id)


def test_history_newest_first_and_last_runs(tmp_path):
    history = HistoryStore(tmp_path / "h.jsonl")
    history.append(RunRecord("a", "A", "backup", "2026-12-01T10:00:00+01:00"))
    history.append(RunRecord("b", "B", "backup", "2026-12-02T10:00:00+01:00"))
    history.append(
        RunRecord("a", "A", "backup", "2026-12-03T10:00:00+01:00", status=RunStatus.FAILED)
    )
    assert [r.started[:10] for r in history.records()] == ["2026-12-03", "2026-12-02", "2026-12-01"]
    assert history.last_runs()["a"].status == RunStatus.FAILED
    assert history.last_run("b").job_name == "B"
