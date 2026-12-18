"""Platform-neutral schedule maths: descriptions, OnCalendar text, run times."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from yabackup.models import WEEKDAY_NAMES, Frequency, Schedule


def describe(schedule: Schedule) -> str:
    """Short text for the Jobs page, e.g. 'Daily at 02:00' or 'Mon, Thu at 03:00'."""
    time = f"{schedule.hour:02d}:{schedule.minute:02d}"
    match schedule.frequency:
        case Frequency.HOURLY:
            return f"Every hour at :{schedule.minute:02d}"
        case Frequency.EVERY_N_HOURS:
            first = schedule.run_hours()[0]
            return f"Every {schedule.interval_hours} hours from {first:02d}:{schedule.minute:02d}"
        case Frequency.DAILY:
            return f"Daily at {time}"
        case Frequency.WEEKLY:
            days = sorted(set(schedule.weekdays))
            if len(days) == 7:
                return f"Every day at {time}"
            if days == [0, 1, 2, 3, 4]:
                return f"Weekdays at {time}"
            return f"{', '.join(WEEKDAY_NAMES[d] for d in days)} at {time}"
        case Frequency.MONTHLY:
            return f"Monthly on the {ordinal(schedule.day_of_month)} at {time}"
        case _:
            return f"Custom: {schedule.on_calendar}"


def ordinal(day: int) -> str:
    suffix = "th" if 10 <= day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix}"


def to_on_calendar(schedule: Schedule) -> str:
    """systemd OnCalendar expression for a schedule."""
    minute = f"{schedule.minute:02d}"
    hour = f"{schedule.hour:02d}"
    match schedule.frequency:
        case Frequency.HOURLY:
            return f"*-*-* *:{minute}:00"
        case Frequency.EVERY_N_HOURS:
            first = schedule.run_hours()[0]
            return f"*-*-* {first:02d}/{schedule.interval_hours}:{minute}:00"
        case Frequency.DAILY:
            return f"*-*-* {hour}:{minute}:00"
        case Frequency.WEEKLY:
            days = ",".join(WEEKDAY_NAMES[d] for d in sorted(set(schedule.weekdays)))
            return f"{days} *-*-* {hour}:{minute}:00"
        case Frequency.MONTHLY:
            return f"*-*-{schedule.day_of_month:02d} {hour}:{minute}:00"
        case _:
            return schedule.on_calendar.strip()


def validate(schedule: Schedule) -> str:
    """Problem with a structured schedule, or '' when it is fine."""
    if schedule.frequency == Frequency.WEEKLY and not schedule.weekdays:
        return "Choose at least one day of the week."
    if schedule.frequency == Frequency.CUSTOM and not schedule.on_calendar.strip():
        return "Schedule expression is empty."
    return ""


def _fires_on(schedule: Schedule, day: date) -> bool:
    if schedule.frequency == Frequency.WEEKLY:
        return day.weekday() in schedule.weekdays
    if schedule.frequency == Frequency.MONTHLY:
        return day.day == schedule.day_of_month
    return True


def _times_on(schedule: Schedule, day: date) -> list[datetime]:
    if not _fires_on(schedule, day):
        return []
    return [datetime(day.year, day.month, day.day, hour, schedule.minute)
            for hour in schedule.run_hours()]


def next_run(schedule: Schedule, after: datetime) -> datetime | None:
    """First run strictly after `after` (naive local time); None for custom."""
    if schedule.frequency == Frequency.CUSTOM or validate(schedule):
        return None
    for offset in range(0, 62):
        for moment in _times_on(schedule, after.date() + timedelta(days=offset)):
            if moment > after:
                return moment
    return None


def previous_run(schedule: Schedule, at: datetime) -> datetime | None:
    """Last run at or before `at` (naive local time); None for custom."""
    if schedule.frequency == Frequency.CUSTOM or validate(schedule):
        return None
    for offset in range(0, 62):
        for moment in reversed(_times_on(schedule, at.date() - timedelta(days=offset))):
            if moment <= at:
                return moment
    return None


def format_next(moment: datetime | None) -> str:
    return moment.strftime("%a %Y-%m-%d %H:%M") if moment else ""
