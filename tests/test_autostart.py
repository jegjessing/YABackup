"""Start YABackup on login: XDG entry, LaunchAgent, Windows Run key."""

import plistlib
import sys
import types

from yabackup import __main__ as cli
from yabackup import autostart, system


def test_enable_writes_minimized_entry(as_platform):
    as_platform("linux")
    autostart.enable()

    text = autostart.entry_path().read_text(encoding="utf-8")
    assert autostart.is_enabled()
    assert '"-m" "yabackup" "--minimized"' in text
    assert "X-GNOME-Autostart-enabled=true" in text


def test_disable_removes_entry_and_is_idempotent(as_platform):
    as_platform("linux")
    autostart.enable()
    autostart.disable()
    autostart.disable()

    assert not autostart.is_enabled()
    assert not autostart.entry_path().exists()


def test_exec_line_escapes_reserved_characters():
    text = autostart.render_entry(python='/opt/my "py"/100%/$bin')

    assert 'Exec="/opt/my \\\\"py\\\\"/100%%/\\\\$bin" "-m"' in text


def test_macos_launch_agent(as_platform, tmp_path):
    as_platform("macos")
    autostart.enable()

    path = autostart.entry_path()
    assert path == tmp_path / "LaunchAgents" / "com.yabackup.app.plist"
    plist = plistlib.loads(path.read_bytes())
    assert plist["Label"] == "com.yabackup.app"
    assert plist["RunAtLoad"] is True
    assert plist["ProgramArguments"] == [sys.executable, "-m", "yabackup", "--minimized"]
    assert "KeepAlive" not in plist
    assert autostart.is_enabled()
    autostart.disable()
    assert not path.exists() and not autostart.is_enabled()


def test_frozen_command_has_no_module_arguments(as_platform, monkeypatch):
    as_platform("macos")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert autostart.render_launch_agent()["ProgramArguments"] == [sys.executable,
                                                                   "--minimized"]


class FakeWinreg(types.SimpleNamespace):
    """Just enough of winreg for the Run key."""

    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        super().__init__(values={})

    class _Key:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def OpenKey(self, root, path):  # noqa: N802 - winreg's names
        assert (root, path) == ("HKCU", autostart.RUN_KEY)
        return self._Key()

    CreateKey = OpenKey  # noqa: N815

    def QueryValueEx(self, key, name):  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        self.values[name] = value

    def DeleteValue(self, key, name):  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_windows_run_key(as_platform, monkeypatch):
    as_platform("windows")
    fake = FakeWinreg()
    monkeypatch.setattr(autostart, "_winreg", lambda: fake)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\YABackup\YABackup.exe")

    assert not autostart.is_enabled()
    autostart.enable()
    assert fake.values["YABackup"] == '"C:\\Program Files\\YABackup\\YABackup.exe" --minimized'
    assert autostart.is_enabled()
    autostart.disable()
    autostart.disable()
    assert not autostart.is_enabled()


def test_self_command(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert system.self_command() == [sys.executable, "-m", "yabackup"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert system.self_command() == [sys.executable]


def test_minimized_flag_reaches_gui(monkeypatch):
    calls = []

    def fake_run_gui(argv, minimized=False):
        calls.append(minimized)
        return 0

    monkeypatch.setattr("yabackup.app.run_gui", fake_run_gui)

    assert cli.main(["--minimized"]) == 0
    assert calls == [True]
