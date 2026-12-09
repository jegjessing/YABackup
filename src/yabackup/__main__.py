"""Entry point: `yabackup` opens the GUI; `yabackup run-job <id>` runs headless."""

from __future__ import annotations

import argparse
import sys


def _run_job(job_id: str, notify: bool) -> int:
    from yabackup.config import ConfigStore
    from yabackup.history import HistoryStore, RunStatus
    from yabackup.jobs import JobContext, run_backup_job
    from yabackup.logs import setup_logging
    from yabackup.notify import send_desktop_notification
    from yabackup.restic.client import ResticClient
    from yabackup.restic.parser import ItemError
    from yabackup.restic.process import ResticNotFound, find_restic
    from yabackup.secrets import KeyringSecretStore, SecretError

    setup_logging()
    config = ConfigStore().load()
    try:
        job = config.job(job_id)
        repository = config.repository(job.repository_id)
        binary = find_restic(config.settings.restic_path)
        secrets = KeyringSecretStore()
    except (KeyError, ResticNotFound, SecretError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    def on_event(event) -> None:
        if isinstance(event, ItemError):
            print(f"warning: {event.item}: {event.message}", file=sys.stderr)

    client = ResticClient(binary, repository, secrets, config.settings.cache_dir)
    context = JobContext(client, HistoryStore(), trigger="schedule")
    record = run_backup_job(job, context, on_event=on_event, on_stage=print)
    print(f"{record.status.value}: {record.message or record.snapshot_id}")
    if notify and config.settings.notifications:
        send_desktop_notification(record)
    return 0 if record.status in (RunStatus.SUCCESS, RunStatus.WARNING) else 1


def _list_jobs() -> int:
    from yabackup.config import ConfigStore

    config = ConfigStore().load()
    for job in config.jobs:
        print(f"{job.id}\t{job.name}\t{', '.join(job.sources)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yabackup", description="Desktop GUI for restic")
    parser.add_argument(
        "--minimized", action="store_true", help="start hidden in the system tray"
    )
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run-job", help="run a backup job without the GUI")
    run.add_argument("job_id")
    run.add_argument("--no-notify", action="store_true", help="no desktop notification")
    commands.add_parser("list-jobs", help="list configured jobs")
    args = parser.parse_args(argv)

    if args.command == "run-job":
        return _run_job(args.job_id, notify=not args.no_notify)
    if args.command == "list-jobs":
        return _list_jobs()
    from yabackup.app import run_gui

    return run_gui(sys.argv, minimized=args.minimized)


if __name__ == "__main__":
    sys.exit(main())
