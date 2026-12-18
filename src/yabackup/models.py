"""Plain data model for repositories, jobs, retention and schedules."""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any

from yabackup.restic.backends import BackendKind


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Compression(StrEnum):
    AUTO = "auto"
    OFF = "off"
    MAX = "max"


@dataclass
class Repository:
    name: str
    backend: BackendKind = BackendKind.LOCAL
    settings: dict[str, str] = field(default_factory=dict)
    compression: Compression = Compression.AUTO
    upload_limit_kib: int = 0
    download_limit_kib: int = 0
    id: str = field(default_factory=new_id)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Repository:
        known = _known(cls, data)
        known["backend"] = BackendKind(known.get("backend", BackendKind.LOCAL))
        known["compression"] = Compression(known.get("compression", Compression.AUTO))
        return cls(**known)


@dataclass
class RetentionPolicy:
    keep_last: int = 0
    keep_hourly: int = 0
    keep_daily: int = 7
    keep_weekly: int = 4
    keep_monthly: int = 12
    keep_yearly: int = 0
    keep_within: str = ""
    prune: bool = True
    enabled: bool = False

    @property
    def has_rules(self) -> bool:
        counts = (
            self.keep_last,
            self.keep_hourly,
            self.keep_daily,
            self.keep_weekly,
            self.keep_monthly,
            self.keep_yearly,
        )
        return any(n > 0 for n in counts) or bool(self.keep_within.strip())

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RetentionPolicy:
        return cls(**_known(cls, data))


class Frequency(StrEnum):
    HOURLY = "hourly"
    EVERY_N_HOURS = "hours"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    CUSTOM = "custom"  # a raw systemd OnCalendar expression; Linux only


# Every-N-hours intervals that divide a day evenly, so the run times are the
# same every day on systemd, launchd and Task Scheduler alike.
HOUR_INTERVALS = (2, 3, 4, 6, 8, 12)
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")  # index 0 = Monday
MAX_DAY_OF_MONTH = 28  # every month has it


@dataclass
class Schedule:
    """When a job runs. Rendered to systemd, launchd or Task Scheduler.

    `time` is "HH:MM" local time; for HOURLY only its minutes are used, for
    EVERY_N_HOURS it is the first run of the day (its hour is taken modulo the
    interval). `weekdays` holds 0 (Monday) .. 6 (Sunday).
    """

    enabled: bool = False
    frequency: Frequency = Frequency.DAILY
    time: str = "02:00"
    interval_hours: int = 6
    weekdays: list[int] = field(default_factory=lambda: [0])
    day_of_month: int = 1
    on_calendar: str = ""  # only used by Frequency.CUSTOM
    persistent: bool = True
    randomized_delay_minutes: int = 0

    @property
    def hour(self) -> int:
        return _parse_time(self.time)[0]

    @property
    def minute(self) -> int:
        return _parse_time(self.time)[1]

    def run_hours(self) -> list[int]:
        """The hours of the day this schedule fires (all days it fires on)."""
        if self.frequency == Frequency.HOURLY:
            return list(range(24))
        if self.frequency == Frequency.EVERY_N_HOURS:
            step = self.interval_hours
            return list(range(self.hour % step, 24, step))
        return [self.hour]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Schedule:
        data = dict(data)
        if "frequency" not in data:  # config written before structured schedules
            migrated = migrate_on_calendar(data.get("on_calendar") or "daily")
            data.update({"on_calendar": "", **migrated})
        known = _known(cls, data)
        known["frequency"] = Frequency(known.get("frequency", Frequency.DAILY))
        return cls(**known)


def _parse_time(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not match:
        return 0, 0
    return min(int(match[1]), 23), min(int(match[2]), 59)


_DAY_INDEX = {name.lower(): index for index, name in enumerate(WEEKDAY_NAMES)}
_ON_CALENDAR = re.compile(
    r"(?:(?P<days>[A-Za-z]{3}(?:,[A-Za-z]{3})*)\s+)?"
    r"\*-\*-(?P<dom>\*|\d{1,2})\s+"
    r"(?P<hour>\*|\d{1,2})(?:/(?P<step>\d{1,2}))?:(?P<minute>\d{1,2})(?::00)?"
)
_SHORTHANDS = {
    "hourly": {"frequency": "hourly", "time": "00:00"},
    "daily": {"frequency": "daily", "time": "00:00"},
    "weekly": {"frequency": "weekly", "time": "00:00", "weekdays": [0]},
    "monthly": {"frequency": "monthly", "time": "00:00", "day_of_month": 1},
}


def migrate_on_calendar(expression: str) -> dict[str, Any]:
    """Map an old systemd OnCalendar string to structured schedule fields.

    The old presets and simple expressions become structured schedules; any
    other expression is kept as a custom (Linux-only) schedule.
    """
    expression = " ".join(expression.split())
    custom = {"frequency": Frequency.CUSTOM.value, "on_calendar": expression}
    if expression.lower() in _SHORTHANDS:
        return dict(_SHORTHANDS[expression.lower()])
    match = _ON_CALENDAR.fullmatch(expression)
    if not match:
        return custom
    days, dom, hour, step = match["days"], match["dom"], match["hour"], match["step"]
    minute = int(match["minute"])
    if minute > 59 or (hour != "*" and int(hour) > 23):
        return custom
    if hour == "*":
        if days or dom != "*" or step:
            return custom
        return {"frequency": "hourly", "time": f"00:{minute:02d}"}
    time = f"{int(hour):02d}:{minute:02d}"
    if step:
        interval = int(step)
        if days or dom != "*" or int(hour) >= interval:
            return custom
        if interval == 1:
            return {"frequency": "hourly", "time": f"00:{minute:02d}"}
        if interval not in HOUR_INTERVALS:
            return custom
        return {"frequency": "hours", "time": time, "interval_hours": interval}
    if days:
        if dom != "*" or any(d.lower() not in _DAY_INDEX for d in days.split(",")):
            return custom
        weekdays = sorted({_DAY_INDEX[d.lower()] for d in days.split(",")})
        return {"frequency": "weekly", "time": time, "weekdays": weekdays}
    if dom != "*":
        if not 1 <= int(dom) <= MAX_DAY_OF_MONTH:
            return custom
        return {"frequency": "monthly", "time": time, "day_of_month": int(dom)}
    return {"frequency": "daily", "time": time}


@dataclass
class BackupJob:
    name: str
    repository_id: str
    sources: list[str] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    exclude_if_present: list[str] = field(default_factory=list)
    exclude_caches: bool = True
    one_file_system: bool = False
    exclude_larger_than: str = ""
    tags: list[str] = field(default_factory=list)
    retention: RetentionPolicy = field(default_factory=RetentionPolicy)
    schedule: Schedule = field(default_factory=Schedule)
    check_after_backup: bool = False
    id: str = field(default_factory=new_id)

    @property
    def job_tag(self) -> str:
        """Tag added to every snapshot of this job, used to scope retention."""
        return f"yabackup-job:{self.id}"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BackupJob:
        known = _known(cls, data)
        known["retention"] = RetentionPolicy.from_dict(known.get("retention") or {})
        known["schedule"] = Schedule.from_dict(known.get("schedule") or {})
        return cls(**known)


@dataclass
class AppSettings:
    restic_path: str = ""
    notifications: bool = True
    close_to_tray: bool = True
    cache_dir: str = ""
    theme: str = "system"  # system, light or dark
    sidebar_collapsed: bool = False
    restore_tested: bool = False  # a real restore has finished at least once
    setup_hidden: bool = False  # the Overview's "Get started" card was dismissed

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        settings = cls(**_known(cls, data))
        if settings.theme not in ("system", "light", "dark"):
            settings.theme = "system"
        return settings


def to_dict(obj: Any) -> dict[str, Any]:
    return asdict(obj)


def _known(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    """Keep only keys the dataclass knows, so old/new configs still load."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in dict(data).items() if k in names}
