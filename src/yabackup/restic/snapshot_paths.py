"""Convert between native file paths and the paths inside a restic snapshot.

On Linux and macOS they are the same. On Windows restic stores a file
`C:\\Users\\me\\a.txt` in the snapshot as `/C/Users/me/a.txt`: the volume
name, colon stripped, becomes the first directory (restic
internal/archiver/tree.go, `pathComponents`). `restic ls` path filters must
be such snapshot paths ("All path filters must be absolute, starting with a
forward slash", cmd/restic/cmd_ls.go), as must `restore --include` patterns
(doc/050_restore.rst: pass the path within the snapshot verbatim). Backup's
verbose output reports files by snapshot path; excluded files by native path.
"""

from __future__ import annotations

import re

from yabackup import system

_DRIVE = re.compile(r"^([A-Za-z]):(?:[\\/]|$)")
_SNAPSHOT_DRIVE = re.compile(r"^/([A-Za-z])(?:/|$)")


def to_snapshot(path: str) -> str:
    """Native path (or an existing snapshot path) -> path inside the snapshot."""
    if not system.IS_WINDOWS:
        return path
    match = _DRIVE.match(path)
    if match:
        rest = path[match.end():].replace("\\", "/").strip("/")
        return f"/{match[1]}" + (f"/{rest}" if rest else "")
    return path.replace("\\", "/")


def to_native(path: str) -> str:
    """Path inside the snapshot -> native path.

    A trailing slash (restic's mark for a directory in backup's per-file
    reports) is kept as a trailing backslash.
    """
    if not system.IS_WINDOWS:
        return path
    match = _SNAPSHOT_DRIVE.match(path)
    if not match:
        return path
    rest = path[match.end():].strip("/").replace("/", "\\")
    native = f"{match[1]}:\\{rest}"
    if rest and path.endswith("/"):
        native += "\\"
    return native


def drive_of(snapshot_path: str) -> str:
    """The drive letter of a Windows snapshot path ('/C/Users' -> 'C'), or ''."""
    match = _SNAPSHOT_DRIVE.match(snapshot_path)
    return match[1] if match else ""
