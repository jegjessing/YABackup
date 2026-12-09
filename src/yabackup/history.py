"""Run history: one JSON object per line in history.jsonl."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from yabackup import paths


class RunStatus(StrEnum):
    SUCCESS = "success"
    WARNING = "warning"  # finished, but some files were skipped
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class RunRecord:
    job_id: str
    job_name: str
    operation: str
    started: str
    finished: str = ""
    status: RunStatus = RunStatus.SUCCESS
    message: str = ""
    snapshot_id: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    trigger: str = "manual"

    @property
    def started_at(self) -> datetime:
        return datetime.fromisoformat(self.started)

    @property
    def duration_seconds(self) -> float:
        if not self.finished:
            return 0.0
        return (datetime.fromisoformat(self.finished) - self.started_at).total_seconds()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunRecord:
        names = cls.__dataclass_fields__.keys()
        known = {k: v for k, v in data.items() if k in names}
        known["status"] = RunStatus(known.get("status", RunStatus.SUCCESS))
        return cls(**known)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class HistoryStore:
    MAX_RECORDS = 2000

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.data_dir() / "history.jsonl"
        self._lock = threading.Lock()

    def append(self, record: RunRecord) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(asdict(record)) + "\n")
            self._trim()

    def records(self, job_id: str | None = None, limit: int = 500) -> list[RunRecord]:
        """Newest first."""
        if not self.path.exists():
            return []
        records = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                record = RunRecord.from_dict(json.loads(line))
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
            if job_id is None or record.job_id == job_id:
                records.append(record)
        records.reverse()
        return records[:limit]

    def last_run(self, job_id: str) -> RunRecord | None:
        runs = self.records(job_id, limit=1)
        return runs[0] if runs else None

    def last_runs(self) -> dict[str, RunRecord]:
        """Most recent run per job id, read in one pass."""
        latest: dict[str, RunRecord] = {}
        for record in self.records(limit=self.MAX_RECORDS):
            latest.setdefault(record.job_id, record)
        return latest

    def _trim(self) -> None:
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if len(lines) > self.MAX_RECORDS:
            keep = lines[-self.MAX_RECORDS:]
            self.path.write_text("\n".join(keep) + "\n", encoding="utf-8")
