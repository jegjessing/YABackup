"""Entry point: `yabackup` opens the GUI; `yabackup run-job <id>` runs headless."""

from __future__ import annotations

import argparse
import random
import sys
import time
from datetime import datetime


def _attach_parent_console() -> None:
    """Windowed Windows build started from a terminal: print to that terminal.

    A GUI-subsystem exe gets no console, so sys.stdout is None. AttachConsole
    (ATTACH_PARENT_PROCESS) joins the console of the cmd/PowerShell window that
    started it, if any; started by Task Scheduler there is none.
    """
    from yabackup import system

    if not system.IS_WINDOWS or (sys.stdout is not None and sys.stderr is not None):
        return
    import ctypes

    attach_parent_process = -1
    if not ctypes.windll.kernel32.AttachConsole(attach_parent_process):
        return
    if sys.stdout is None:
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115


def _ensure_output_streams() -> None:
    """A windowed (no console) Windows build has sys.stdout/stderr = None.

    Headless runs then write what they would print to a log file instead.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    from yabackup import paths

    log_dir = paths.data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = open(log_dir / "run-job.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    stream.write(f"--- {datetime.now().isoformat(timespec='seconds')}\n")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _is_due(job, history, since: str) -> bool:
    """Has a scheduled time passed since `since` and the last scheduled run?

    Used by launchd agents, which also start at login (RunAtLoad) to catch up
    on runs missed while the Mac was off.
    """
    from yabackup.scheduler.calendar import previous_run

    def local(text: str) -> datetime:
        return datetime.fromisoformat(text).astimezone().replace(tzinfo=None)

    last = local(since)
    for record in history.records(job.id, limit=50):
        if record.trigger == "schedule":
            last = max(last, local(record.started))
            break
    slot = previous_run(job.schedule, datetime.now())
    return slot is not None and slot > last


def _run_job(job_id: str, notify: bool, random_delay: int = 0, due_since: str = "") -> int:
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
    history = HistoryStore()
    if due_since and not _is_due(job, history, due_since):
        print(f"{job.name}: nothing missed, not running now")
        return 0
    if random_delay > 0:
        delay = random.uniform(0, random_delay * 60)
        print(f"waiting {delay / 60:.1f} minutes (random delay)", flush=True)
        time.sleep(delay)

    def on_event(event) -> None:
        if isinstance(event, ItemError):
            print(f"warning: {event.item}: {event.message}", file=sys.stderr)

    client = ResticClient(binary, repository, secrets, config.settings.cache_dir)
    context = JobContext(client, history, trigger="schedule")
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
    args_given = sys.argv[1:] if argv is None else argv
    if any(a in ("-h", "--help", "run-job", "list-jobs") for a in args_given):
        _attach_parent_console()
    parser = argparse.ArgumentParser(prog="yabackup", description="Desktop GUI for restic")
    parser.add_argument(
        "--minimized", action="store_true", help="start hidden in the system tray"
    )
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run-job", help="run a backup job without the GUI")
    run.add_argument("job_id")
    run.add_argument("--no-notify", action="store_true", help="no desktop notification")
    run.add_argument("--random-delay", type=int, default=0, metavar="MINUTES",
                     help="first wait a random time up to MINUTES (used on macOS)")
    run.add_argument("--due-since", default="", metavar="ISO-TIME",
                     help="only run if a scheduled time passed since ISO-TIME and since "
                          "the last scheduled run (used on macOS to catch up at login)")
    commands.add_parser("list-jobs", help="list configured jobs")
    args = parser.parse_args(argv)

    if args.command == "run-job":
        _ensure_output_streams()
        return _run_job(args.job_id, notify=not args.no_notify,
                        random_delay=args.random_delay, due_since=args.due_since)
    if args.command == "list-jobs":
        return _list_jobs()
    from yabackup.app import run_gui

    return run_gui(sys.argv, minimized=args.minimized)


if __name__ == "__main__":
    sys.exit(main())
