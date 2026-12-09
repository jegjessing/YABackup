"""Start YABackup on login via an XDG autostart entry.

The entry file itself is the source of truth, so turning autostart off in the
desktop's own settings is reflected in YABackup.
"""

from __future__ import annotations

import sys
from pathlib import Path

from yabackup import APP_NAME, paths

ENTRY_NAME = "yabackup.desktop"


def entry_path() -> Path:
    return paths.autostart_dir() / ENTRY_NAME


def _quote(arg: str) -> str:
    """Quote an argument for a desktop entry Exec line (Desktop Entry spec)."""
    escaped = "".join(f"\\{c}" if c in '"`$\\' else c for c in arg)
    # The Exec value is itself a string value, so backslashes are escaped again.
    escaped = escaped.replace("\\", "\\\\").replace("%", "%%")
    return f'"{escaped}"'


def render_entry(python: str | None = None) -> str:
    exec_line = " ".join(_quote(a) for a in [python or sys.executable, "-m", "yabackup",
                                              "--minimized"])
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


def is_enabled() -> bool:
    return entry_path().exists()


def enable() -> None:
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_entry(), encoding="utf-8")


def disable() -> None:
    entry_path().unlink(missing_ok=True)


def set_enabled(enabled: bool) -> None:
    if enabled:
        enable()
    else:
        disable()
