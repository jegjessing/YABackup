"""High level restic operations bound to one repository."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from yabackup.models import BackupJob, Repository, RetentionPolicy
from yabackup.restic import commands, parser
from yabackup.restic.process import (
    EventCallback,
    ResticCommandError,
    ResticProcess,
    Result,
)
from yabackup.secrets import SecretStore


class CancelToken:
    """Shared between a UI and a running operation to request cancel."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._process: ResticProcess | None = None

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            if self._process:
                self._process.cancel()

    def attach(self, process: ResticProcess | None) -> None:
        with self._lock:
            self._process = process
            if process and self._event.is_set():
                process.cancel()


@dataclass
class RestoreRequest:
    snapshot_id: str
    target: str
    includes: list[str]
    overwrite: str = "if-changed"
    verify: bool = False
    dry_run: bool = False


class ResticClient:
    def __init__(
        self,
        binary: str,
        repository: Repository,
        secrets: SecretStore,
        cache_dir: str = "",
    ) -> None:
        self.binary = binary
        self.repository = repository
        self.secrets = secrets
        self.cache_dir = cache_dir

    # -- plumbing ---------------------------------------------------------

    def _invocation(self, args: list[str], streaming: bool = False) -> commands.Invocation:
        env = commands.repository_environment(self.repository, self.secrets)
        return commands.Invocation(args=args, env=env, streaming=streaming)

    def run(
        self,
        args: list[str],
        streaming: bool = False,
        on_event: EventCallback | None = None,
        cancel: CancelToken | None = None,
        check: bool = True,
    ) -> Result:
        options = commands.global_options(self.repository, self.cache_dir)
        process = ResticProcess(self.binary, options, self._invocation(args, streaming))
        if cancel:
            cancel.attach(process)
        try:
            result = process.run(on_event)
        finally:
            if cancel:
                cancel.attach(None)
        if check and not result.ok:
            raise ResticCommandError(result)
        return result

    # -- repository -------------------------------------------------------

    def init(self) -> Result:
        return self.run(commands.init_args())

    def test_connection(self) -> Result:
        """Opens the repository and reads its config; checks password too."""
        return self.run(commands.cat_config_args())

    def check(
        self, read_data_subset: str = "", on_event: EventCallback | None = None,
        cancel: CancelToken | None = None, retry_lock: str = "",
    ) -> Result:
        return self.run(
            commands.check_args(read_data_subset, retry_lock), streaming=True,
            on_event=on_event, cancel=cancel,
        )

    def unlock(self) -> Result:
        return self.run(commands.unlock_args())

    def stats(self, mode: str = "restore-size") -> dict:
        return parser.parse_json_object(self.run(commands.stats_args(mode)).stdout)

    def prune(self, cancel: CancelToken | None = None) -> Result:
        return self.run(commands.prune_args(), cancel=cancel)

    # -- snapshots --------------------------------------------------------

    def snapshots(self, tag: str | None = None) -> list[parser.Snapshot]:
        return parser.parse_snapshots(self.run(commands.snapshots_args(tag)).stdout)

    def list_directory(self, snapshot_id: str, path: str) -> list[parser.Node]:
        result = self.run(commands.ls_args(snapshot_id, path))
        return parser.parse_ls(result.stdout, path)

    def diff(self, first: str, second: str) -> parser.DiffResult:
        return parser.parse_diff(self.run(commands.diff_args(first, second)).stdout)

    def forget_snapshots(self, snapshot_ids: list[str], prune: bool = False) -> Result:
        return self.run(commands.forget_snapshots_args(snapshot_ids, prune))

    def forget_preview(
        self, policy: RetentionPolicy, tag: str | None = None
    ) -> list[parser.ForgetGroup]:
        result = self.run(commands.forget_args(policy, tag=tag, dry_run=True))
        return parser.parse_forget(result.stdout)

    def apply_retention(
        self, policy: RetentionPolicy, tag: str | None = None,
        cancel: CancelToken | None = None, retry_lock: str = "",
    ) -> Result:
        return self.run(commands.forget_args(policy, tag=tag, retry_lock=retry_lock),
                        cancel=cancel)

    # -- backup / restore -------------------------------------------------

    def backup(
        self, job: BackupJob, on_event: EventCallback | None = None,
        cancel: CancelToken | None = None, dry_run: bool = False,
    ) -> Result:
        """Back up the job's sources. With dry_run nothing is written."""
        result = self.run(
            commands.backup_args(job, dry_run=dry_run), streaming=True, on_event=on_event,
            cancel=cancel, check=False,
        )
        if not (result.ok or result.partial):
            raise ResticCommandError(result)
        return result

    def restore(
        self, request: RestoreRequest, on_event: EventCallback | None = None,
        cancel: CancelToken | None = None,
    ) -> Result:
        args = commands.restore_args(
            request.snapshot_id,
            request.target,
            request.includes,
            overwrite=request.overwrite,
            verify=request.verify,
            dry_run=request.dry_run,
        )
        return self.run(args, streaming=True, on_event=on_event, cancel=cancel)
