"""What the Overview page shows: job health and the stat cards (no Qt).

Colours carry a fixed meaning (see :data:`yabackup.ui.theme.TINTS`): a
:class:`Tone` maps to green (good), amber (attention), red (problem) or slate
(nothing to judge yet). Information-only cards use blue, violet or teal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from yabackup.config import Config
from yabackup.format import format_ago, format_bytes
from yabackup.history import RunRecord, RunStatus
from yabackup.models import BackupJob, Frequency, Schedule
from yabackup.scheduler import calendar

OVERDUE_FACTOR = 2  # a scheduled job is overdue after this many missed intervals


class Tone(StrEnum):
    NEUTRAL = "neutral"  # nothing has run yet: no verdict
    GOOD = "good"
    ATTENTION = "attention"
    PROBLEM = "problem"


TONE_TINT = {
    Tone.NEUTRAL: "slate",
    Tone.GOOD: "green",
    Tone.ATTENTION: "amber",
    Tone.PROBLEM: "red",
}
TONE_TOKEN = {  # dot / text colour of a tone on a plain surface
    Tone.NEUTRAL: "muted",
    Tone.GOOD: "success",
    Tone.ATTENTION: "warning",
    Tone.PROBLEM: "danger",
}
_SEVERITY = [Tone.NEUTRAL, Tone.GOOD, Tone.ATTENTION, Tone.PROBLEM]


def worst(tones: list[Tone]) -> Tone:
    return max(tones, key=_SEVERITY.index, default=Tone.NEUTRAL)


def format_when(moment: datetime, now: datetime) -> str:
    """'today 02:00', 'tomorrow 02:00', 'Mon 22 Dec 02:00'."""
    time = moment.strftime("%H:%M")
    days = (moment.date() - now.date()).days
    if days == 0:
        return f"today {time}"
    if days == 1:
        return f"tomorrow {time}"
    if days == -1:
        return f"yesterday {time}"
    return f"{moment.strftime('%a')} {moment.day} {moment.strftime('%b')} {time}"


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def schedule_interval(schedule: Schedule) -> timedelta | None:
    """Longest gap between two runs of a schedule; None when it can't be known."""
    match schedule.frequency:
        case Frequency.HOURLY:
            return timedelta(hours=1)
        case Frequency.EVERY_N_HOURS:
            return timedelta(hours=max(schedule.interval_hours, 1))
        case Frequency.DAILY:
            return timedelta(days=1)
        case Frequency.WEEKLY:
            days = sorted(set(schedule.weekdays))
            if not days:
                return None
            gaps = [(b - a) for a, b in zip(days, days[1:] + [days[0] + 7], strict=True)]
            return timedelta(days=max(gaps))
        case Frequency.MONTHLY:
            return timedelta(days=31)
        case _:
            return None


@dataclass
class JobHealth:
    job: BackupJob
    tone: Tone
    result: str  # "Succeeded 2 h ago", "Failed yesterday", "Not run yet"
    reason: str = ""  # first line of the run message, or why it is overdue
    last: RunRecord | None = None  # the run the verdict is about
    last_good: RunRecord | None = None  # newest run that saved a snapshot


def job_health(job: BackupJob, runs: list[RunRecord], now: datetime) -> JobHealth:
    """Verdict on one job from its runs (newest first)."""
    backups = [r for r in runs if r.operation == "backup"]
    last = backups[0] if backups else None
    last_good = next((r for r in backups if r.status in (RunStatus.SUCCESS,
                                                         RunStatus.WARNING)), None)
    if last is None:
        return JobHealth(job, Tone.NEUTRAL, "Not run yet")
    ago = format_ago(last.started_at, now)
    reason = first_line(last.message)
    if last.status == RunStatus.FAILED:
        return JobHealth(job, Tone.PROBLEM, f"Failed {ago}", reason or "The backup failed.",
                         last, last_good)
    if last.status == RunStatus.CANCELLED:
        return JobHealth(job, Tone.ATTENTION, f"Cancelled {ago}",
                         "The last run was stopped before it finished.", last, last_good)
    interval = schedule_interval(job.schedule) if job.schedule.enabled else None
    if interval and now - last.started_at > OVERDUE_FACTOR * interval:
        return JobHealth(job, Tone.ATTENTION, f"Overdue · last run {ago}",
                         "Scheduled runs have not happened. Is the computer asleep or "
                         "the schedule off?", last, last_good)
    if last.status == RunStatus.WARNING:
        return JobHealth(job, Tone.ATTENTION, f"Warnings {ago}",
                         reason or "Some files could not be read.", last, last_good)
    return JobHealth(job, Tone.GOOD, f"Succeeded {ago}", "", last, last_good)


def all_job_health(config: Config, runs: list[RunRecord], now: datetime) -> list[JobHealth]:
    by_job: dict[str, list[RunRecord]] = {}
    for record in runs:  # newest first
        by_job.setdefault(record.job_id, []).append(record)
    return [job_health(job, by_job.get(job.id, []), now) for job in config.jobs]


@dataclass
class StatCard:
    key: str
    title: str
    icon: str
    tint: str
    value: str
    detail: str
    tooltip: str = ""


def last_backup_card(health: list[JobHealth], now: datetime) -> StatCard:
    """Green only when every job that ran is fine; slate when nothing ever ran."""
    ran = [h for h in health if h.last is not None]
    if not ran:
        detail = "No backup has run yet" if health else "Create a job to start backing up"
        return StatCard("last", "Last backup", "rotate-ccw-clock", "slate", "Never", detail)
    tone = worst([h.tone for h in ran])
    good = [h.last_good for h in ran if h.last_good]
    newest = max(good, key=lambda r: r.started_at) if good else None
    value = format_ago(newest.started_at, now) if newest else "None saved"
    if value == "just now":
        value = "Just now"
    troubled = [h for h in ran if h.tone == tone] if tone != Tone.GOOD else []
    if troubled:
        names = ", ".join(h.job.name for h in troubled[:2])
        more = f" +{len(troubled) - 2}" if len(troubled) > 2 else ""
        if tone == Tone.PROBLEM:
            verb = "failed"
        else:
            verb = "needs attention" if len(troubled) == 1 else "need attention"
        detail = f"{names}{more} {verb}"
    elif newest:
        detail = f"{newest.job_name} · {format_when(newest.started_at, now)}"
    else:
        detail = ""
    tooltip = (f"Newest saved snapshot: {newest.job_name}, "
               f"{newest.started_at.strftime('%Y-%m-%d %H:%M')}" if newest else "")
    return StatCard("last", "Last backup", "rotate-ccw-clock", TONE_TINT[tone], value, detail,
                    tooltip)


def next_scheduled_run(jobs: list[BackupJob], now: datetime) -> tuple[datetime, BackupJob] | None:
    naive = now.replace(tzinfo=None)
    upcoming = []
    for job in jobs:
        if job.schedule.enabled:
            moment = calendar.next_run(job.schedule, naive)
            if moment:
                upcoming.append((moment, job))
    return min(upcoming, key=lambda pair: pair[0]) if upcoming else None


def jobs_card(config: Config, now: datetime) -> StatCard:
    jobs = config.jobs
    if not jobs:
        return StatCard("jobs", "Jobs", "hard-drive-upload", "blue", "0", "No jobs yet")
    scheduled = sum(1 for job in jobs if job.schedule.enabled)
    parts = [f"{scheduled} scheduled" if scheduled else "None scheduled"]
    nxt = next_scheduled_run(jobs, now)
    tooltip = ""
    if nxt:
        parts.append(f"next {format_when(nxt[0], now.replace(tzinfo=None))}")
        tooltip = f"Next run: {nxt[1].name}, {calendar.format_next(nxt[0])}"
    return StatCard("jobs", "Jobs", "hard-drive-upload", "blue", str(len(jobs)),
                    " · ".join(parts), tooltip)


def protected_card(health: list[JobHealth]) -> StatCard:
    """Size and files of each job's newest saved snapshot, added up."""
    summaries = [h.last_good.summary for h in health if h.last_good and h.last_good.summary]
    if not summaries:
        return StatCard("data", "Protected data", "shield-check", "violet", "—",
                        "Shown after the first backup")
    size = sum(s.get("total_bytes_processed", 0) or 0 for s in summaries)
    files = sum(s.get("total_files_processed", 0) or 0 for s in summaries)
    jobs = len(summaries)
    detail = f"{files:,} file{'' if files == 1 else 's'} in {jobs} job{'' if jobs == 1 else 's'}"
    return StatCard("data", "Protected data", "shield-check", "violet", format_bytes(size),
                    detail, "Size of the files in each job's newest snapshot, added up")


def repositories_card(config: Config) -> StatCard:
    repos = config.repositories
    if not repos:
        return StatCard("repos", "Repositories", "database", "teal", "0", "None added yet")
    unused = [r for r in repos if not config.jobs_for_repository(r.id)]
    names = ", ".join(r.name for r in repos[:3]) + (f" +{len(repos) - 3}" if len(repos) > 3
                                                     else "")
    detail = f"{len(unused)} without a job" if unused and len(repos) > 1 else names
    return StatCard("repos", "Repositories", "database", "teal", str(len(repos)), detail,
                    ", ".join(r.name for r in repos))


def stat_cards(config: Config, health: list[JobHealth], now: datetime) -> list[StatCard]:
    return [last_backup_card(health, now), jobs_card(config, now), protected_card(health),
            repositories_card(config)]


@dataclass
class SetupStep:
    key: str
    title: str
    text: str
    done: bool
    target: str  # page key: repositories, jobs, snapshots


def setup_steps(config: Config, health: list[JobHealth]) -> list[SetupStep]:
    backed_up = any(h.last_good for h in health)
    return [
        SetupStep("repository", "Add a repository",
                  "Choose where the encrypted backups are stored.",
                  bool(config.repositories), "repositories"),
        SetupStep("job", "Create a job",
                  "Pick folders to back up, a schedule and how long to keep snapshots.",
                  bool(config.jobs), "jobs"),
        SetupStep("backup", "Run your first backup",
                  "Run a job now to save the first snapshot.", backed_up, "jobs"),
        SetupStep("restore", "Test a restore",
                  "Restore a file into a new folder: a backup is only proven once restored.",
                  config.settings.restore_tested, "snapshots"),
    ]
