import logging

from yabackup.history import HistoryStore, RunStatus
from yabackup.jobs import JobContext, run_backup_job
from yabackup.restic.client import ResticClient
from yabackup.restic.process import Result, _mask_credentials


def test_missing_repository_recognised_from_old_restic_output():
    # restic 0.16 exits with 1 (not 10) and words the error like this:
    stderr = (
        "Fatal: unable to open config file: stat repo/config: no such file or directory\n"
        "Is there a repository at the following location?"
    )
    old = Result(1, "", stderr)
    assert old.error_message().startswith("No repository was found at this location.")


def test_other_errors_are_passed_through():
    assert Result(1, "", "ssh: connect to host nas: timed out").error_message() == (
        "ssh: connect to host nas: timed out"
    )


def test_mask_credentials():
    assert _mask_credentials("rest:https://me:secret@h:8000/") == "rest:https://***:***@h:8000/"
    assert _mask_credentials("sftp:jarl@nas:/home/r") == "sftp:jarl@nas:/home/r"


def test_log_has_command_and_error_but_no_password(
    caplog, restic_binary, local_repository, secrets, backup_job, tmp_path
):
    caplog.set_level(logging.INFO, logger="yabackup")
    client = ResticClient(restic_binary, local_repository, secrets)
    record = run_backup_job(backup_job, JobContext(client, HistoryStore(tmp_path / "h")))

    assert record.status == RunStatus.FAILED  # repository was never initialized
    assert record.message.startswith("No repository was found")
    text = caplog.text
    assert "backup --tag" in text
    assert "exit 10" in text
    assert "correct horse battery staple" not in text
