"""Per-OS behaviour: paths, finding restic, cancel, notifications, run-job."""

import io
import os
import signal
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import ClassVar

import pytest

from yabackup import __main__ as cli
from yabackup import notify, paths, system
from yabackup.history import HistoryStore, RunRecord, RunStatus
from yabackup.models import BackupJob, Frequency, Schedule
from yabackup.restic import installer, process
from yabackup.restic.commands import Invocation
from yabackup.restic.parser import Verbose


@pytest.fixture
def no_overrides(monkeypatch, tmp_path):
    for name in ("YABACKUP_CONFIG_DIR", "YABACKUP_DATA_DIR", "XDG_CONFIG_HOME",
                 "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return tmp_path / "home"


# -- paths --------------------------------------------------------------------


def test_linux_paths_are_xdg(as_platform, no_overrides):
    as_platform("linux")
    assert paths.config_dir() == no_overrides / ".config" / "yabackup"
    assert paths.data_dir() == no_overrides / ".local" / "share" / "yabackup"


def test_macos_paths(as_platform, no_overrides):
    as_platform("macos")
    support = no_overrides / "Library" / "Application Support" / "YABackup"
    assert paths.config_dir() == support
    assert paths.data_dir() == support


def test_windows_paths(as_platform, no_overrides, monkeypatch):
    as_platform("windows")
    monkeypatch.setenv("APPDATA", r"C:\Users\me\AppData\Roaming")
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\me\AppData\Local")
    assert paths.config_dir() == Path(r"C:\Users\me\AppData\Roaming") / "YABackup"
    assert paths.data_dir() == Path(r"C:\Users\me\AppData\Local") / "YABackup"


def test_overrides_win_on_every_platform(as_platform, monkeypatch, tmp_path):
    monkeypatch.setenv("YABACKUP_CONFIG_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("YABACKUP_DATA_DIR", str(tmp_path / "d"))
    for name in ("linux", "macos", "windows"):
        as_platform(name)
        assert paths.config_dir() == tmp_path / "c"
        assert paths.data_dir() == tmp_path / "d"


# -- finding restic -----------------------------------------------------------------


def _executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


def _norm(paths) -> list[str]:
    """shutil.which on Windows returns the PATHEXT spelling (restic.EXE)."""
    return [os.path.normcase(str(p)) for p in paths]


def test_find_restic_order(monkeypatch, tmp_path, no_overrides):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    name = process.restic_executable_name()  # restic.exe on Windows
    bundle = tmp_path / "bundle"
    on_path = _executable(tmp_path / "path" / name)
    installed = _executable(process.default_install_dir() / name)
    configured = _executable(tmp_path / "configured" / name)
    monkeypatch.setenv("PATH", str(on_path.parent))

    assert _norm(process.restic_candidates(str(configured))) == _norm(
        [configured, on_path, installed]
    )
    # Frozen with a bundled copy: it comes right after the configured path.
    bundled = _executable(bundle / "restic" / name)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    assert system.bundled_restic() == bundled
    assert _norm(process.restic_candidates()[:2]) == _norm([bundled, on_path])
    assert process.find_restic() == str(bundled)
    assert process.find_restic(str(configured)) == str(configured)


def test_find_restic_falls_back_to_install_dir(monkeypatch, tmp_path, no_overrides):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    installed = _executable(process.default_install_dir() / process.restic_executable_name())
    assert process.find_restic() == str(installed)


def test_find_restic_windows_ignores_execute_bit(as_platform, monkeypatch, tmp_path):
    as_platform("windows")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    exe = tmp_path / "local" / "Programs" / "restic" / "restic.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")  # not executable by POSIX rules
    assert process.default_install_dir() == tmp_path / "local" / "Programs" / "restic"
    assert process.find_restic() == str(exe)


def test_bundled_restic_is_none_when_not_frozen(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert system.bundled_restic() is None


# -- installer ------------------------------------------------------------------


def test_windows_asset_suffix(as_platform, monkeypatch):
    as_platform("windows")
    monkeypatch.setattr(installer.platform, "machine", lambda: "AMD64")
    assert installer.release_asset_suffix() == "windows_amd64.zip"
    as_platform("macos")
    monkeypatch.setattr(installer.platform, "machine", lambda: "arm64")
    assert installer.release_asset_suffix() == "darwin_arm64.bz2"


def test_windows_download_unpacks_zip(as_platform, monkeypatch, tmp_path):
    import hashlib
    import json

    as_platform("windows")
    monkeypatch.setattr(installer.platform, "machine", lambda: "AMD64")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("restic_0.20.0_windows_amd64.exe", b"MZ fake restic")
    archive = buffer.getvalue()
    name = "restic_0.20.0_windows_amd64.zip"
    host = "https://github.com/x/"
    files = {
        installer.RELEASE_API: json.dumps({"tag_name": "v0.20.0", "assets": [
            {"name": name, "browser_download_url": host + name},
            {"name": "SHA256SUMS", "browser_download_url": host + "SHA256SUMS"},
        ]}).encode(),
        host + name: archive,
        host + "SHA256SUMS": f"{hashlib.sha256(archive).hexdigest()}  {name}\n".encode(),
    }
    target = installer.download_restic(tmp_path / "Programs" / "restic",
                                       fetch=files.__getitem__)
    assert target == tmp_path / "Programs" / "restic" / "restic.exe"
    assert target.read_bytes() == b"MZ fake restic"


def test_zip_without_exe_is_rejected():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("README.txt", b"hi")
    with pytest.raises(installer.InstallError, match="exactly one"):
        installer._unpack("x.zip", buffer.getvalue())


# -- running and cancelling restic on Windows ------------------------------------


class FakePopen:
    instances: ClassVar[list] = []

    def __init__(self, argv, **kwargs):
        self.kwargs = kwargs
        self.signals = []
        self.stdout = io.StringIO("")
        self.stderr = io.StringIO("")
        self.killed = False
        FakePopen.instances.append(self)

    def poll(self):
        return None

    def send_signal(self, sig):
        self.signals.append(sig)

    def kill(self):
        self.killed = True

    def wait(self):
        return 0


def test_windows_restic_gets_process_group_and_ctrl_break(as_platform, monkeypatch):
    as_platform("windows")
    FakePopen.instances = []
    monkeypatch.setattr(process.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(process.threading, "Timer",
                        lambda delay, fn: type("T", (), {"start": lambda self: None})())
    run = process.ResticProcess("restic.exe", [], Invocation(["snapshots"]))
    run.run()
    popen = FakePopen.instances[0]
    assert popen.kwargs["creationflags"] == (
        system.CREATE_NEW_PROCESS_GROUP | system.CREATE_NO_WINDOW
    )
    run.cancel()
    assert popen.signals == [getattr(signal, "CTRL_BREAK_EVENT", 1)]


def test_posix_cancel_sends_sigint(as_platform, monkeypatch):
    as_platform("linux")
    FakePopen.instances = []
    monkeypatch.setattr(process.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(process.threading, "Timer",
                        lambda delay, fn: type("T", (), {"start": lambda self: None})())
    run = process.ResticProcess("restic", [], Invocation(["snapshots"]))
    run.run()
    assert "creationflags" not in FakePopen.instances[0].kwargs
    run.cancel()
    assert FakePopen.instances[0].signals == [signal.SIGINT]


def test_failed_interrupt_is_tolerated():
    class Broken:
        def send_signal(self, sig):
            raise OSError("no console")

    process._interrupt(Broken())  # logged, not raised; the kill timer follows


# -- notifications ----------------------------------------------------------------


def _record(name='My "docs" \\ job', status=RunStatus.FAILED):
    return RunRecord("j1", name, "backup", "2026-12-18T02:00:00+01:00", status=status,
                     message="boom")


def test_macos_notification_passes_text_as_arguments(as_platform, monkeypatch):
    as_platform("macos")
    monkeypatch.setattr(notify.shutil, "which", lambda name: f"/usr/bin/{name}")
    command = notify.notification_command(_record())
    assert command[:3] == ["/usr/bin/osascript", "-e", notify.OSASCRIPT]
    assert command[3] == "Backup 'My \"docs\" \\ job' failed"
    assert command[4] == "boom"
    assert "docs" not in notify.OSASCRIPT


def test_linux_and_windows_notifications(as_platform, monkeypatch):
    monkeypatch.setattr(notify.shutil, "which", lambda name: f"/usr/bin/{name}")
    as_platform("linux")
    assert notify.notification_command(_record())[0] == "/usr/bin/notify-send"
    as_platform("windows")
    assert notify.notification_command(_record()) is None


# -- headless run-job ----------------------------------------------------------------


def test_run_job_without_console_streams_logs_to_file(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert cli.main(["run-job", "missing"]) == 2
    log = paths.data_dir() / "logs" / "run-job.log"
    assert "Unknown job" in log.read_text(encoding="utf-8")
    sys.stdout.close()


def _job(**schedule) -> BackupJob:
    return BackupJob("Docs", "r", id="j1", schedule=Schedule(enabled=True, **schedule))


def test_due_check(monkeypatch):
    history = HistoryStore()
    job = _job(frequency=Frequency.DAILY, time="02:00")
    now = datetime.now()
    slot = now.replace(hour=2, minute=0, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    before = (slot - timedelta(hours=1)).astimezone().isoformat()
    after = (slot + timedelta(minutes=1)).astimezone().isoformat()

    # Installed before the last 02:00 and never run since: due (missed while off).
    assert cli._is_due(job, history, before)
    # Installed after it: nothing missed (no run right after installing).
    assert not cli._is_due(job, history, after)
    # A scheduled run after the slot: not due; a manual one does not count.
    history.append(RunRecord("j1", "Docs", "backup", after, trigger="manual"))
    assert cli._is_due(job, history, before)
    history.append(RunRecord("j1", "Docs", "backup", after, trigger="schedule"))
    assert not cli._is_due(job, history, before)


def test_run_job_skips_when_not_due(monkeypatch, capsys, local_repository, backup_job,
                                    restic_binary):
    from yabackup.config import Config, ConfigStore

    config = Config()
    config.settings.restic_path = restic_binary
    config.upsert_repository(local_repository)
    config.upsert_job(backup_job)
    ConfigStore().save(config)
    monkeypatch.setattr("yabackup.secrets.KeyringSecretStore", lambda: object())
    future = (datetime.now() + timedelta(days=1)).astimezone().isoformat()
    assert cli.main(["run-job", backup_job.id, "--due-since", future]) == 0
    assert "nothing missed" in capsys.readouterr().out
    assert HistoryStore().last_run(backup_job.id) is None


def test_random_delay_sleeps(monkeypatch, local_repository, backup_job, restic_binary,
                             secrets):
    from yabackup.config import Config, ConfigStore
    from yabackup.restic.client import ResticClient

    ResticClient(restic_binary, local_repository, secrets).init()
    config = Config()
    config.settings.restic_path = restic_binary
    config.settings.notifications = False
    config.upsert_repository(local_repository)
    config.upsert_job(backup_job)
    ConfigStore().save(config)
    monkeypatch.setattr("yabackup.secrets.KeyringSecretStore", lambda: secrets)
    slept = []
    monkeypatch.setattr(cli.time, "sleep", slept.append)
    monkeypatch.setattr(cli.random, "uniform", lambda a, b: b)
    assert cli.main(["run-job", backup_job.id, "--random-delay", "3"]) == 0
    assert slept == [180]


# -- Windows snapshot paths ---------------------------------------------------------


def test_snapshot_paths_windows(as_platform):
    from yabackup.restic.snapshot_paths import drive_of, to_native, to_snapshot

    as_platform("windows")
    assert to_snapshot(r"C:\Users\me\a.txt") == "/C/Users/me/a.txt"
    assert to_snapshot("C:\\") == "/C"
    assert to_snapshot("D:/data") == "/D/data"
    assert to_snapshot("/C/Users") == "/C/Users"  # already a snapshot path
    assert to_snapshot("/") == "/"
    assert to_native("/C/Users/me/a.txt") == r"C:\Users\me\a.txt"
    assert to_native("/C") == "C:\\"
    assert to_native("/C/Users/me/docs/") == "C:\\Users\\me\\docs\\"  # folder
    assert to_native("/") == "/"
    assert drive_of("/C/Users") == "C" and drive_of("/") == ""


def test_snapshot_paths_unchanged_on_posix(as_platform):
    from yabackup.restic.snapshot_paths import to_native, to_snapshot

    for name in ("linux", "macos"):
        as_platform(name)
        assert to_snapshot("/home/me/a.txt") == "/home/me/a.txt"
        assert to_native("/home/me/a.txt") == "/home/me/a.txt"


class RecordingClient:
    """A ResticClient whose restic runs are recorded, not executed."""

    def __new__(cls, ls_output=""):
        from yabackup.models import Repository
        from yabackup.restic.client import ResticClient
        from yabackup.restic.process import Result
        from yabackup.secrets import MemorySecretStore

        client = ResticClient("restic.exe", Repository("r"), MemorySecretStore())
        client.calls = []

        def run(args, streaming=False, on_event=None, cancel=None, check=True):
            client.calls.append(args)
            if on_event:
                on_event(Verbose("new", "/C/Users/me/a.txt"))
            return Result(0, ls_output if args[0] == "ls" else "", "")

        client.run = run
        return client


def test_windows_paths_in_ls_restore_and_backup(as_platform):
    from yabackup.restic.client import RestoreRequest

    as_platform("windows")
    client = RecordingClient()
    client.list_directory("abc", r"C:\Users\me")
    assert client.calls[-1] == ["ls", "abc", "/C/Users/me"]

    client.restore(RestoreRequest("abc", r"D:\restore", [r"C:\Users\me\docs"]))
    assert client.calls[-1][:4] == ["restore", "abc", "--target", r"D:\restore"]
    assert client.calls[-1][-2:] == ["--include", "/C/Users/me/docs"]

    events = []
    client.backup(BackupJob("j", "r", sources=[r"C:\Users\me"]), on_event=events.append)
    assert events[0].item == r"C:\Users\me\a.txt"


def test_windows_restore_to_original_location_per_drive(as_platform):
    from yabackup.restic.client import ORIGINAL_LOCATION, RestoreRequest

    as_platform("windows")
    client = RecordingClient()
    client.restore(RestoreRequest("abc", ORIGINAL_LOCATION,
                                  ["/C/Users/me/docs", "/D/data", "/C/Users/me/x.txt"]))
    restores = [c for c in client.calls if c[0] == "restore"]
    assert restores[0][:4] == ["restore", "abc:/C", "--target", "C:\\"]
    assert restores[0].count("--include") == 2 and "/Users/me/docs" in restores[0]
    assert restores[1][:4] == ["restore", "abc:/D", "--target", "D:\\"]
    assert restores[1][-2:] == ["--include", "/data"]


def test_windows_restore_whole_snapshot_to_original_location(as_platform):
    from yabackup.restic.client import ORIGINAL_LOCATION, RestoreRequest

    as_platform("windows")
    ls = ('{"struct_type":"node","name":"C","path":"/C","type":"dir"}\n'
          '{"struct_type":"node","name":"E","path":"/E","type":"dir"}\n')
    client = RecordingClient(ls)
    client.restore(RestoreRequest("abc", ORIGINAL_LOCATION, []))
    restores = [c for c in client.calls if c[0] == "restore"]
    assert [r[1] for r in restores] == ["abc:/C", "abc:/E"]
    assert all("--include" not in r for r in restores)


def test_posix_restore_to_original_location_is_unchanged(as_platform):
    from yabackup.restic.client import ORIGINAL_LOCATION, RestoreRequest

    as_platform("linux")
    client = RecordingClient()
    client.restore(RestoreRequest("abc", ORIGINAL_LOCATION, ["/home/me/docs"]))
    assert client.calls == [["restore", "abc", "--target", "/", "--overwrite", "if-changed",
                             "--include", "/home/me/docs"]]


def test_windows_cli_without_parent_console_logs_to_file(as_platform, monkeypatch):
    import ctypes
    import types

    as_platform("windows")
    attached = []
    kernel32 = types.SimpleNamespace(AttachConsole=lambda pid: attached.append(pid) or 0)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel32),
                        raising=False)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert cli.main(["run-job", "missing"]) == 2
    assert attached == [-1]  # ATTACH_PARENT_PROCESS
    log = paths.data_dir() / "logs" / "run-job.log"
    assert "Unknown job" in log.read_text(encoding="utf-8")
    sys.stdout.close()
