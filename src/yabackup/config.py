"""Persist repositories, jobs and settings as a JSON file.

Secrets are never written here; they live in the keyring (see secrets.py).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from yabackup import paths
from yabackup.models import AppSettings, BackupJob, Repository, to_dict

CONFIG_VERSION = 1


@dataclass
class Config:
    repositories: list[Repository] = field(default_factory=list)
    jobs: list[BackupJob] = field(default_factory=list)
    settings: AppSettings = field(default_factory=AppSettings)

    def repository(self, repository_id: str) -> Repository:
        for repo in self.repositories:
            if repo.id == repository_id:
                return repo
        raise KeyError(f"Unknown repository: {repository_id}")

    def job(self, job_id: str) -> BackupJob:
        for job in self.jobs:
            if job.id == job_id:
                return job
        raise KeyError(f"Unknown job: {job_id}")

    def jobs_for_repository(self, repository_id: str) -> list[BackupJob]:
        return [j for j in self.jobs if j.repository_id == repository_id]

    def upsert_repository(self, repo: Repository) -> None:
        _upsert(self.repositories, repo)

    def upsert_job(self, job: BackupJob) -> None:
        _upsert(self.jobs, job)

    def remove_repository(self, repository_id: str) -> None:
        if self.jobs_for_repository(repository_id):
            raise ValueError("Repository is still used by one or more jobs.")
        self.repositories = [r for r in self.repositories if r.id != repository_id]

    def remove_job(self, job_id: str) -> None:
        self.jobs = [j for j in self.jobs if j.id != job_id]


def _upsert(items: list, item) -> None:
    for index, existing in enumerate(items):
        if existing.id == item.id:
            items[index] = item
            return
    items.append(item)


class ConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.config_dir() / "config.json"

    def load(self) -> Config:
        if not self.path.exists():
            return Config()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return Config(
            repositories=[Repository.from_dict(r) for r in data.get("repositories", [])],
            jobs=[BackupJob.from_dict(j) for j in data.get("jobs", [])],
            settings=AppSettings.from_dict(data.get("settings", {})),
        )

    def save(self, config: Config) -> None:
        data = {
            "version": CONFIG_VERSION,
            "repositories": [to_dict(r) for r in config.repositories],
            "jobs": [to_dict(j) for j in config.jobs],
            "settings": to_dict(config.settings),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write atomically so a crash never leaves a half-written config.
        handle, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".config-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
