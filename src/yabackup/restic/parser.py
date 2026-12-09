"""Parse restic --json output into typed objects."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Progress:
    """A status line from backup or restore."""

    percent_done: float = 0.0
    total_files: int = 0
    files_done: int = 0
    total_bytes: int = 0
    bytes_done: int = 0
    seconds_elapsed: int = 0
    seconds_remaining: int | None = None
    current_files: list[str] = field(default_factory=list)
    error_count: int = 0


@dataclass
class Summary:
    """Final summary message of a command (backup, restore, check...)."""

    data: dict[str, Any]

    @property
    def snapshot_id(self) -> str | None:
        return self.data.get("snapshot_id")


@dataclass
class ItemError:
    message: str
    item: str = ""
    during: str = ""


@dataclass
class ExitError:
    code: int
    message: str


@dataclass
class Verbose:
    """Per-file report of `backup -vv`: action is new, modified, unchanged, ..."""

    action: str
    item: str
    data_size: int = 0
    data_size_in_repo: int = 0


@dataclass
class Excluded:
    """A file or folder skipped by an exclude rule (`backup -vv`, restic 0.18+)."""

    item: str


@dataclass
class TextLine:
    """A line that was not JSON (some restic messages are plain text)."""

    text: str


Event = Progress | Summary | ItemError | ExitError | Verbose | Excluded | TextLine


def parse_event(line: str) -> Event | None:
    line = line.strip()
    if not line:
        return None
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return TextLine(line)
    if not isinstance(data, dict):
        return TextLine(line)
    kind = data.get("message_type")
    if kind == "status":
        return Progress(
            percent_done=float(data.get("percent_done", 0.0)),
            total_files=int(data.get("total_files", 0)),
            files_done=int(data.get("files_done", data.get("files_restored", 0))),
            total_bytes=int(data.get("total_bytes", 0)),
            bytes_done=int(data.get("bytes_done", data.get("bytes_restored", 0))),
            seconds_elapsed=int(data.get("seconds_elapsed", 0)),
            seconds_remaining=data.get("seconds_remaining"),
            current_files=list(data.get("current_files") or []),
            error_count=int(data.get("error_count", 0)),
        )
    if kind == "summary":
        return Summary(data)
    if kind == "error":
        error = data.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else str(error)
        return ItemError(message or line, data.get("item", ""), data.get("during", ""))
    if kind == "exit_error":
        return ExitError(int(data.get("code", 1)), data.get("message", ""))
    if kind == "verbose_status":
        return Verbose(
            data.get("action", ""),
            data.get("item", ""),
            int(data.get("data_size", 0) or 0),
            int(data.get("data_size_in_repo", 0) or 0),
        )
    if kind == "excluded_item":
        return Excluded(data.get("item", ""))
    return TextLine(line)


def parse_time(value: str) -> datetime:
    """Parse restic's RFC3339 timestamps (nanosecond precision) to local time."""
    value = value.replace("Z", "+00:00")
    date_part, _, rest = value.partition(".")
    if rest:
        digits = "".join(ch for ch in rest if ch.isdigit())
        tz = rest[len(digits):]
        value = f"{date_part}.{digits[:6].ljust(6, '0')}{tz}"
    return datetime.fromisoformat(value).astimezone()


@dataclass
class Snapshot:
    id: str
    short_id: str
    time: datetime
    hostname: str
    username: str
    paths: list[str]
    tags: list[str]
    summary: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Snapshot:
        return cls(
            id=data["id"],
            short_id=data.get("short_id", data["id"][:8]),
            time=parse_time(data["time"]),
            hostname=data.get("hostname", ""),
            username=data.get("username", ""),
            paths=list(data.get("paths") or []),
            tags=list(data.get("tags") or []),
            summary=data.get("summary") or {},
        )

    @property
    def user_tags(self) -> list[str]:
        return [t for t in self.tags if not t.startswith("yabackup-job:")]

    @property
    def job_id(self) -> str | None:
        for tag in self.tags:
            if tag.startswith("yabackup-job:"):
                return tag.split(":", 1)[1]
        return None


def parse_snapshots(output: str) -> list[Snapshot]:
    data = _last_json_document(output)
    snapshots = [Snapshot.from_json(item) for item in data or []]
    return sorted(snapshots, key=lambda s: s.time, reverse=True)


@dataclass
class Node:
    name: str
    path: str
    type: str
    size: int = 0
    mtime: datetime | None = None
    permissions: str = ""

    @property
    def is_dir(self) -> bool:
        return self.type == "dir"


def parse_ls(output: str, parent: str) -> list[Node]:
    """Direct children of `parent` from `restic ls --json snap parent`."""
    parent = parent.rstrip("/") or "/"
    nodes: list[Node] = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if data.get("struct_type") != "node" and data.get("message_type") != "node":
            continue
        path = data.get("path", "")
        if path.rstrip("/") == parent.rstrip("/") or path == parent:
            continue  # the listed directory itself
        mtime = parse_time(data["mtime"]) if data.get("mtime") else None
        nodes.append(
            Node(
                name=data.get("name", ""),
                path=path,
                type=data.get("type", "file"),
                size=int(data.get("size", 0) or 0),
                mtime=mtime,
                permissions=data.get("permissions", ""),
            )
        )
    nodes.sort(key=lambda n: (not n.is_dir, n.name.lower()))
    return nodes


@dataclass
class ForgetGroup:
    keep: list[Snapshot]
    remove: list[Snapshot]
    reasons: dict[str, list[str]]


def parse_forget(output: str) -> list[ForgetGroup]:
    groups = []
    for group in _last_json_document(output) or []:
        reasons = {
            r["snapshot"]["id"]: list(r.get("matches") or [])
            for r in group.get("reasons") or []
        }
        groups.append(
            ForgetGroup(
                keep=[Snapshot.from_json(s) for s in group.get("keep") or []],
                remove=[Snapshot.from_json(s) for s in group.get("remove") or []],
                reasons=reasons,
            )
        )
    return groups


def parse_json_object(output: str) -> dict[str, Any]:
    data = _last_json_document(output)
    return data if isinstance(data, dict) else {}


def last_summary(output: str) -> dict[str, Any]:
    for line in reversed(output.splitlines()):
        event = parse_event(line)
        if isinstance(event, Summary):
            return event.data
    return {}


def _last_json_document(output: str) -> Any:
    """restic may print text before the JSON; take the last parseable line."""
    for line in reversed(output.strip().splitlines()):
        line = line.strip()
        if line.startswith(("[", "{")):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


@dataclass
class DiffResult:
    changes: list[tuple[str, str]]  # (modifier, path): + added, - removed, M modified, ...
    statistics: dict[str, Any]


def parse_diff(output: str) -> DiffResult:
    changes: list[tuple[str, str]] = []
    statistics: dict[str, Any] = {}
    for line in output.splitlines():
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        if data.get("message_type") == "change":
            changes.append((data.get("modifier", "?"), data.get("path", "")))
        elif data.get("message_type") == "statistics":
            statistics = data
    return DiffResult(changes, statistics)
