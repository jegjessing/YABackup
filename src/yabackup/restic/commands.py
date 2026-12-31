"""Build restic command lines and environments. Pure functions, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field

from yabackup.models import BackupJob, Compression, Repository, RetentionPolicy
from yabackup.restic.backends import backend_spec
from yabackup.secrets import PASSWORD_FIELD, SecretError, SecretStore

# Environment variables we never inherit from the parent process, so a stray
# RESTIC_REPOSITORY in the user's shell can't redirect a backup.
_SCRUBBED_ENV = (
    "RESTIC_REPOSITORY",
    "RESTIC_REPOSITORY_FILE",
    "RESTIC_PASSWORD",
    "RESTIC_PASSWORD_FILE",
    "RESTIC_PASSWORD_COMMAND",
)


@dataclass
class Invocation:
    """A restic subcommand plus the environment that points it at a repo."""

    args: list[str]
    env: dict[str, str] = field(default_factory=dict)
    streaming: bool = False  # True when stdout is one JSON message per line


def repository_url(repo: Repository) -> str:
    return backend_spec(repo.backend).build_url(repo.settings)


def repository_environment(repo: Repository, secrets: SecretStore) -> dict[str, str]:
    """Environment variables needed to open the repository."""
    password = secrets.get(repo.id, PASSWORD_FIELD)
    if not password:
        raise SecretError(f"No password stored for repository '{repo.name}'.")
    env = {"RESTIC_REPOSITORY": repository_url(repo), "RESTIC_PASSWORD": password}
    spec = backend_spec(repo.backend)
    for spec_field in spec.fields:
        if not spec_field.env:
            continue
        if spec_field.secret:
            value = secrets.get(repo.id, spec_field.key) or ""
        else:
            value = repo.settings.get(spec_field.key, "").strip()
        if value:
            env[spec_field.env] = value
    return env


def scrubbed_environment(base: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in base.items() if k not in _SCRUBBED_ENV}


def global_options(repo: Repository, cache_dir: str = "") -> list[str]:
    options = ["--json"]
    if repo.compression != Compression.AUTO:
        options += ["--compression", repo.compression.value]
    if repo.upload_limit_kib > 0:
        options += ["--limit-upload", str(repo.upload_limit_kib)]
    if repo.download_limit_kib > 0:
        options += ["--limit-download", str(repo.download_limit_kib)]
    if cache_dir:
        options += ["--cache-dir", cache_dir]
    return options


def init_args() -> list[str]:
    return ["init"]


def cat_config_args() -> list[str]:
    return ["cat", "config"]


def backup_args(job: BackupJob, dry_run: bool = False) -> list[str]:
    if not job.sources:
        raise ValueError(f"Job '{job.name}' has no source folders.")
    args = ["backup"]
    if dry_run:
        # -vv makes restic report every file (new/modified/unchanged/excluded).
        args += ["--dry-run", "-vv"]
    for tag in [job.job_tag, *job.tags]:
        args += ["--tag", tag]
    for pattern in job.excludes:
        if pattern.strip():
            args += ["--exclude", pattern.strip()]
    for marker in job.exclude_if_present:
        if marker.strip():
            args += ["--exclude-if-present", marker.strip()]
    if job.exclude_caches:
        args.append("--exclude-caches")
    if job.one_file_system:
        args.append("--one-file-system")
    if job.exclude_larger_than.strip():
        args += ["--exclude-larger-than", job.exclude_larger_than.strip()]
    args.append("--")
    args += job.sources
    return args


def snapshots_args(tag: str | None = None) -> list[str]:
    args = ["snapshots"]
    if tag:
        args += ["--tag", tag]
    return args


def ls_args(snapshot_id: str, path: str) -> list[str]:
    return ["ls", snapshot_id, path]


def diff_args(first: str, second: str) -> list[str]:
    return ["diff", first, second]


def stats_args(mode: str = "restore-size") -> list[str]:
    return ["stats", "--mode", mode]


def check_args(read_data_subset: str = "", retry_lock: str = "") -> list[str]:
    args = ["check"]
    if read_data_subset:
        args += ["--read-data-subset", read_data_subset]
    return args + _retry_lock(retry_lock)


def _retry_lock(duration: str) -> list[str]:
    """Wait up to `duration` (e.g. '10m') for a repository another restic is using."""
    return ["--retry-lock", duration] if duration else []


def unlock_args() -> list[str]:
    return ["unlock"]


def forget_args(
    policy: RetentionPolicy,
    tag: str | None = None,
    dry_run: bool = False,
    prune: bool | None = None,
    retry_lock: str = "",
) -> list[str]:
    if not policy.has_rules:
        raise ValueError("Retention policy keeps nothing; refusing to forget all snapshots.")
    args = ["forget"]
    rules = (
        ("--keep-last", policy.keep_last),
        ("--keep-hourly", policy.keep_hourly),
        ("--keep-daily", policy.keep_daily),
        ("--keep-weekly", policy.keep_weekly),
        ("--keep-monthly", policy.keep_monthly),
        ("--keep-yearly", policy.keep_yearly),
    )
    for flag, count in rules:
        if count > 0:
            args += [flag, str(count)]
    if policy.keep_within.strip():
        args += ["--keep-within", policy.keep_within.strip()]
    if tag:
        args += ["--tag", tag]
    if dry_run:
        # A preview only reads, so a running backup or a stale lock must not block it.
        args += ["--dry-run", "--no-lock"]
    elif policy.prune if prune is None else prune:
        args.append("--prune")
    args += _retry_lock(retry_lock)
    return args


def forget_snapshots_args(snapshot_ids: list[str], prune: bool = False) -> list[str]:
    if not snapshot_ids:
        raise ValueError("No snapshots selected.")
    args = ["forget", *snapshot_ids]
    if prune:
        args.append("--prune")
    return args


def prune_args() -> list[str]:
    return ["prune"]


def restore_args(
    snapshot_id: str,
    target: str,
    includes: list[str] | None = None,
    overwrite: str = "always",
    verify: bool = False,
    dry_run: bool = False,
) -> list[str]:
    args = ["restore", snapshot_id, "--target", target, "--overwrite", overwrite]
    for path in includes or []:
        args += ["--include", path]
    if verify:
        args.append("--verify")
    if dry_run:
        args.append("--dry-run")
    return args
