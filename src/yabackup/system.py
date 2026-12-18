"""What platform YABackup runs on, and how to start YABackup itself.

The flags are module attributes (not functions) so tests can monkeypatch them
to exercise another platform's code path. Code elsewhere reads them as
``system.IS_WINDOWS`` at call time, never ``from yabackup.system import ...``,
so the monkeypatching takes effect.
"""

from __future__ import annotations

import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# Windows process creation flags (values from the Windows SDK, the same as
# subprocess.CREATE_NEW_PROCESS_GROUP / CREATE_NO_WINDOW, which only exist on
# Windows builds of Python).
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def self_command() -> list[str]:
    """The command line that starts YABackup itself (add arguments after it)."""
    if is_frozen():
        return [sys.executable]
    return [sys.executable, "-m", "yabackup"]


def package_root() -> str:
    """The folder that contains the `yabackup` package (for PYTHONPATH)."""
    import yabackup

    return str(Path(yabackup.__file__).resolve().parent.parent)


def bundled_restic() -> Path | None:
    """The restic binary shipped inside a PyInstaller bundle, if any."""
    if not is_frozen():
        return None
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    candidate = Path(base) / "restic" / ("restic.exe" if IS_WINDOWS else "restic")
    return candidate if candidate.is_file() else None


def no_window_kwargs() -> dict:
    """Popen/run keyword arguments so no console window flashes up on Windows.

    YABackup is a windowed app; without CREATE_NO_WINDOW every console program
    it starts (restic, schtasks, powershell) would open a console window.
    """
    if IS_WINDOWS:
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


def restic_cache_hint() -> str:
    """Where restic keeps its cache by default, for display.

    restic uses $RESTIC_CACHE_DIR, else Go's os.UserCacheDir() + "restic".
    """
    if IS_WINDOWS:
        return r"%LOCALAPPDATA%\restic"
    if IS_MACOS:
        return "~/Library/Caches/restic"
    return "$XDG_CACHE_HOME/restic or ~/.cache/restic"
