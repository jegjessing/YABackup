from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from yabackup.models import BackupJob, Repository
from yabackup.restic.backends import BackendKind
from yabackup.secrets import PASSWORD_FIELD, MemorySecretStore


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    """Never touch the real user config, history, systemd units or LaunchAgents."""
    monkeypatch.setenv("YABACKUP_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("YABACKUP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("YABACKUP_SYSTEMD_DIR", str(tmp_path / "systemd"))
    monkeypatch.setenv("YABACKUP_AUTOSTART_DIR", str(tmp_path / "autostart"))
    monkeypatch.setenv("YABACKUP_LAUNCHAGENTS_DIR", str(tmp_path / "LaunchAgents"))
    for name in ("RESTIC_REPOSITORY", "RESTIC_PASSWORD"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def restic_binary() -> str:
    candidate = os.environ.get("YABACKUP_TEST_RESTIC") or shutil.which("restic")
    if not candidate or not Path(candidate).exists():
        pytest.skip("restic binary not available (set YABACKUP_TEST_RESTIC)")
    return candidate


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


@pytest.fixture
def local_repository(tmp_path, secrets) -> Repository:
    repo = Repository(
        name="Local test", backend=BackendKind.LOCAL, settings={"path": str(tmp_path / "repo")}
    )
    secrets.set(repo.id, PASSWORD_FIELD, "correct horse battery staple")
    return repo


@pytest.fixture
def source_tree(tmp_path) -> Path:
    root = tmp_path / "source"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "report.txt").write_text("quarterly numbers\n")
    (root / "photo.jpg").write_bytes(os.urandom(4096))
    (root / "skip.tmp").write_text("temporary")
    return root


@pytest.fixture
def backup_job(local_repository, source_tree) -> BackupJob:
    return BackupJob(
        name="Documents",
        repository_id=local_repository.id,
        sources=[str(source_tree)],
        excludes=["*.tmp"],
        tags=["laptop"],
    )


@pytest.fixture
def as_platform(monkeypatch):
    """Make YABackup's platform checks see another OS: as_platform("windows")."""
    from yabackup import system

    def switch(name: str) -> None:
        monkeypatch.setattr(system, "IS_LINUX", name == "linux")
        monkeypatch.setattr(system, "IS_MACOS", name == "macos")
        monkeypatch.setattr(system, "IS_WINDOWS", name == "windows")

    return switch
