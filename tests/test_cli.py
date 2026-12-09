"""The headless `run-job` command used by systemd timers."""

from yabackup import __main__ as cli
from yabackup import secrets as secrets_module
from yabackup.config import Config, ConfigStore
from yabackup.history import HistoryStore, RunStatus
from yabackup.restic.client import ResticClient


def _save(config_items, restic_binary=""):
    repo, job = config_items
    config = Config()
    config.settings.restic_path = restic_binary
    config.settings.notifications = False
    config.upsert_repository(repo)
    config.upsert_job(job)
    ConfigStore().save(config)


def test_run_job_records_scheduled_run(
    monkeypatch, restic_binary, secrets, local_repository, backup_job, capsys
):
    ResticClient(restic_binary, local_repository, secrets).init()
    _save((local_repository, backup_job), restic_binary)
    monkeypatch.setattr(secrets_module, "KeyringSecretStore", lambda: secrets)

    assert cli.main(["run-job", backup_job.id, "--no-notify"]) == 0

    record = HistoryStore().last_run(backup_job.id)
    assert record.status == RunStatus.SUCCESS
    assert record.trigger == "schedule"
    assert "success" in capsys.readouterr().out


def test_run_job_unknown_id_fails(capsys):
    assert cli.main(["run-job", "nope"]) == 2
    assert "Unknown job" in capsys.readouterr().err


def test_list_jobs(local_repository, backup_job, capsys):
    _save((local_repository, backup_job))
    assert cli.main(["list-jobs"]) == 0
    assert backup_job.id in capsys.readouterr().out
