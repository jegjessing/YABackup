"""Plain data model for repositories, jobs, retention and schedules."""

from __future__ import annotations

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


@dataclass
class Schedule:
    enabled: bool = False
    on_calendar: str = "daily"
    persistent: bool = True
    randomized_delay_minutes: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Schedule:
        return cls(**_known(cls, data))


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
