"""Where YABackup keeps its config, history and logs (XDG locations)."""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    override = os.environ.get("YABACKUP_CONFIG_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "yabackup"


def data_dir() -> Path:
    override = os.environ.get("YABACKUP_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "yabackup"


def systemd_user_dir() -> Path:
    override = os.environ.get("YABACKUP_SYSTEMD_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "systemd" / "user"


def autostart_dir() -> Path:
    override = os.environ.get("YABACKUP_AUTOSTART_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "autostart"
