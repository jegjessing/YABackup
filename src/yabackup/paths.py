"""Where YABackup keeps its config, history and logs.

Linux: XDG locations (~/.config/yabackup, ~/.local/share/yabackup).
macOS: ~/Library/Application Support/YABackup for both config and data.
Windows: %APPDATA%\\YABackup for config, %LOCALAPPDATA%\\YABackup for data.

The YABACKUP_* environment variables override every location.
"""

from __future__ import annotations

import os
from pathlib import Path

from yabackup import system

APP_FOLDER = "YABackup"


def _macos_support_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / APP_FOLDER


def _windows_dir(variable: str, fallback: tuple[str, ...]) -> Path:
    base = os.environ.get(variable) or str(Path.home().joinpath(*fallback))
    return Path(base) / APP_FOLDER


def config_dir() -> Path:
    override = os.environ.get("YABACKUP_CONFIG_DIR")
    if override:
        return Path(override)
    if system.IS_WINDOWS:
        return _windows_dir("APPDATA", ("AppData", "Roaming"))
    if system.IS_MACOS:
        return _macos_support_dir()
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "yabackup"


def data_dir() -> Path:
    override = os.environ.get("YABACKUP_DATA_DIR")
    if override:
        return Path(override)
    if system.IS_WINDOWS:
        return _windows_dir("LOCALAPPDATA", ("AppData", "Local"))
    if system.IS_MACOS:
        return _macos_support_dir()
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "yabackup"


def systemd_user_dir() -> Path:
    override = os.environ.get("YABACKUP_SYSTEMD_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "systemd" / "user"


def launch_agents_dir() -> Path:
    """~/Library/LaunchAgents (macOS scheduled jobs and start on login)."""
    override = os.environ.get("YABACKUP_LAUNCHAGENTS_DIR")
    if override:
        return Path(override)
    return Path.home() / "Library" / "LaunchAgents"


def autostart_dir() -> Path:
    override = os.environ.get("YABACKUP_AUTOSTART_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "autostart"
