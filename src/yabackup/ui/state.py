"""Application state shared by all pages."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from yabackup.config import Config, ConfigStore
from yabackup.history import HistoryStore, RunRecord
from yabackup.jobs import JobContext, run_backup_job
from yabackup.models import BackupJob, Repository
from yabackup.restic.client import ResticClient
from yabackup.restic.installer import ResticStatus, check_restic
from yabackup.restic.process import find_restic
from yabackup.scheduler import SystemdScheduler
from yabackup.secrets import SecretStore
from yabackup.ui.tasks import Task, TaskRunner


class AppState(QObject):
    config_changed = Signal()
    history_changed = Signal()
    job_started = Signal(str, object)  # job id, Task
    job_finished = Signal(object)  # RunRecord
    restic_changed = Signal()  # restic path changed or restic was installed

    def __init__(
        self,
        store: ConfigStore,
        history: HistoryStore,
        secrets: SecretStore,
        scheduler: SystemdScheduler,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.history = history
        self.secrets = secrets
        self.scheduler = scheduler
        self.config: Config = store.load()
        self.tasks = TaskRunner(self)
        self.running_jobs: dict[str, Task] = {}

    # -- config -----------------------------------------------------------

    def save(self) -> None:
        self.store.save(self.config)
        self.config_changed.emit()

    def save_repository(self, repo: Repository) -> None:
        self.config.upsert_repository(repo)
        self.save()

    def save_job(self, job: BackupJob) -> None:
        self.config.upsert_job(job)
        self.save()

    def delete_job(self, job: BackupJob) -> None:
        self.scheduler.remove(job)
        self.config.remove_job(job.id)
        self.save()

    # -- restic -----------------------------------------------------------

    def restic_status(self) -> ResticStatus:
        return check_restic(self.config.settings.restic_path)

    def restic_binary(self) -> str:
        return find_restic(self.config.settings.restic_path)

    def client(self, repo: Repository) -> ResticClient:
        return ResticClient(
            self.restic_binary(), repo, self.secrets, self.config.settings.cache_dir
        )

    def run_job(self, job: BackupJob) -> Task | None:
        """Start a backup job in the background; None if it already runs."""
        if job.id in self.running_jobs:
            return None
        client = self.client(self.config.repository(job.repository_id))
        context = JobContext(client, self.history, trigger="manual")

        def work(task: Task) -> RunRecord:
            return run_backup_job(
                job, context, on_event=task.emit_event, on_stage=task.emit_stage,
                cancel=task.cancel_token,
            )

        task = self.tasks.start(work, on_success=self._job_done, important=True)
        task.signals.failed.connect(lambda _msg, jid=job.id: self.running_jobs.pop(jid, None))
        self.running_jobs[job.id] = task
        self.job_started.emit(job.id, task)
        return task

    def _job_done(self, record: RunRecord) -> None:
        self.running_jobs.pop(record.job_id, None)
        self.job_finished.emit(record)
        self.history_changed.emit()
