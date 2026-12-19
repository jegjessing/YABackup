"""Untick files and folders inside a backup source, kept as exclude patterns.

The job's exclude patterns are the one record of what is skipped. Unticking
an item adds a line with its full path; ticking it again removes that line.
A line that names one full path (no wildcards) shows as an unticked item.

restic splits a pattern into parts on '/' after `filepath.ToSlash` and
compares each part with Go's `filepath.Match` (internal/filter/filter.go), so
a literal path only needs its glob characters escaped. On Linux and macOS a
backslash escapes them. On Windows the backslash is the path separator, and
only '[' can appear in a file name, so it becomes the class '[[]'.
"""

from __future__ import annotations

import ntpath
import posixpath
from collections.abc import Callable, Iterable

from yabackup import system

CHECKED, PARTIAL, UNCHECKED = "checked", "partial", "unchecked"

_POSIX_SPECIAL = set("\\*?[]")


def _win(windows: bool | None) -> bool:
    return system.IS_WINDOWS if windows is None else windows


def _path_module(windows: bool):
    return ntpath if windows else posixpath


def escape(path: str, windows: bool | None = None) -> str:
    """A full path -> an exclude pattern that matches exactly that path."""
    windows = _win(windows)
    if windows:
        return path.replace("[", "[[]")
    return "".join(f"\\{c}" if c in _POSIX_SPECIAL else c for c in path)


def literal_path(pattern: str, windows: bool | None = None) -> str | None:
    """The full path a pattern names, or None if it has wildcards or is relative."""
    windows = _win(windows)
    pattern = pattern.strip()
    out: list[str] = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\" and not windows:
            if i + 1 >= len(pattern):
                return None
            out.append(pattern[i + 1])
            i += 2
            continue
        if c == "[":
            # A class of one character, such as [[] or [*], is that character.
            if i + 2 < len(pattern) and pattern[i + 2] == "]" and pattern[i + 1] not in "^!\\":
                out.append(pattern[i + 1])
                i += 3
                continue
            return None
        if c in "*?":
            return None
        out.append(c)
        i += 1
    path = "".join(out)
    module = _path_module(windows)
    if not path or not module.isabs(path):
        return None
    return module.normpath(path)


def _same(a: str, b: str, windows: bool) -> bool:
    module = _path_module(windows)
    return module.normcase(module.normpath(a)) == module.normcase(module.normpath(b))


def is_within(path: str, parent: str, windows: bool | None = None) -> bool:
    """True if path is parent itself or lies inside it."""
    windows = _win(windows)
    module = _path_module(windows)
    path = module.normcase(module.normpath(path))
    parent = module.normcase(module.normpath(parent))
    if path == parent:
        return True
    prefix = parent if parent.endswith(module.sep) else parent + module.sep
    return path.startswith(prefix)


def skipped_paths(excludes: Iterable[str], windows: bool | None = None) -> list[str]:
    """The full paths that the exclude lines skip one by one."""
    windows = _win(windows)
    return [p for p in (literal_path(line, windows) for line in excludes) if p]


def state(path: str, skipped: list[str], windows: bool | None = None) -> str:
    """Whether an item is backed up (CHECKED), skipped, or partly skipped."""
    windows = _win(windows)
    if any(is_within(path, s, windows) for s in skipped):
        return UNCHECKED
    if any(is_within(s, path, windows) for s in skipped):
        return PARTIAL
    return CHECKED


def skip(path: str, excludes: list[str], windows: bool | None = None) -> list[str]:
    """Exclude lines with path skipped: lines for items inside it are no longer needed."""
    windows = _win(windows)
    kept = [
        line for line in excludes
        if not ((p := literal_path(line, windows)) and is_within(p, path, windows))
    ]
    return [*kept, escape(path, windows)]


def include(
    path: str,
    excludes: list[str],
    list_children: Callable[[str], list[str]],
    windows: bool | None = None,
) -> list[str]:
    """Exclude lines with path backed up again, with everything inside it.

    If a folder above it is skipped, that folder's line is replaced by lines
    for everything in it except the way down to path, so the rest stays
    skipped. list_children gives the full paths of a folder's entries.
    """
    windows = _win(windows)
    module = _path_module(windows)
    result: list[str] = []
    ancestors: list[str] = []
    for line in excludes:
        p = literal_path(line, windows)
        if p and is_within(path, p, windows) and not _same(p, path, windows):
            ancestors.append(p)
        elif not (p and is_within(p, path, windows)):
            result.append(line)
    for ancestor in ancestors:
        folder = ancestor
        while not _same(folder, path, windows):
            rest = module.relpath(path, folder)
            step = module.join(folder, rest.split(module.sep)[0])
            for child in list_children(folder):
                if not _same(child, step, windows):
                    result.append(escape(child, windows))
            folder = step
    return result
