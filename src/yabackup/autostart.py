"""Start YABackup on login, minimized to the tray.

Linux: an XDG autostart entry (~/.config/autostart/yabackup.desktop).
macOS: a LaunchAgent with RunAtLoad (~/Library/LaunchAgents/com.yabackup.app.plist).
Windows: a value under HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.

The entry itself is the source of truth, so turning autostart off in the
system's own settings is reflected in YABackup.
"""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path

from yabackup import APP_NAME, paths, system
from yabackup.scheduler.base import forwarded_environment

ENTRY_NAME = "yabackup.desktop"
LAUNCH_AGENT_LABEL = "com.yabackup.app"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = APP_NAME


def login_command() -> list[str]:
    return [*system.self_command(), "--minimized"]


def entry_path() -> Path:
    if system.IS_MACOS:
        return paths.launch_agents_dir() / f"{LAUNCH_AGENT_LABEL}.plist"
    return paths.autostart_dir() / ENTRY_NAME


# -- Linux ------------------------------------------------------------------


def _quote(arg: str) -> str:
    """Quote an argument for a desktop entry Exec line (Desktop Entry spec)."""
    escaped = "".join(f"\\{c}" if c in '"`$\\' else c for c in arg)
    # The Exec value is itself a string value, so backslashes are escaped again.
    escaped = escaped.replace("\\", "\\\\").replace("%", "%%")
    return f'"{escaped}"'


def render_entry(python: str | None = None) -> str:
    command = login_command()
    if python:
        command[0] = python
    exec_line = " ".join(_quote(a) for a in command)
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=Encrypted, deduplicated backups (restic)\n"
        f"Exec={exec_line}\n"
        "Icon=drive-harddisk\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


# -- macOS ------------------------------------------------------------------


def render_launch_agent() -> dict:
    """LaunchAgent that starts the GUI once at login (no KeepAlive)."""
    plist: dict = {
        "Label": LAUNCH_AGENT_LABEL,
        "ProgramArguments": login_command(),
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }
    env = forwarded_environment()
    if env:
        plist["EnvironmentVariables"] = env
    return plist


# -- Windows ----------------------------------------------------------------


def windows_command_line() -> str:
    command = login_command()
    if not system.is_frozen():
        # pythonw.exe: no console window at login.
        program = Path(command[0])
        if program.name.lower() == "python.exe" and program.with_name("pythonw.exe").exists():
            command[0] = str(program.with_name("pythonw.exe"))
    return subprocess.list2cmdline(command)


def _winreg():
    import winreg  # Windows only

    return winreg


def _registry_value() -> str | None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _type = winreg.QueryValueEx(key, RUN_VALUE)
            return str(value)
    except FileNotFoundError:
        return None


def _set_registry_value(value: str | None) -> None:
    winreg = _winreg()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, value)


# -- public -----------------------------------------------------------------


def is_enabled() -> bool:
    if system.IS_WINDOWS:
        return _registry_value() is not None
    return entry_path().exists()


def enable() -> None:
    if system.IS_WINDOWS:
        _set_registry_value(windows_command_line())
        return
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if system.IS_MACOS:
        # Picked up by launchd at the next login; not loaded now, which would
        # start a second YABackup right away.
        path.write_bytes(plistlib.dumps(render_launch_agent()))
    else:
        path.write_text(render_entry(), encoding="utf-8")


def disable() -> None:
    if system.IS_WINDOWS:
        _set_registry_value(None)
        return
    entry_path().unlink(missing_ok=True)


def set_enabled(enabled: bool) -> None:
    if enabled:
        enable()
    else:
        disable()
