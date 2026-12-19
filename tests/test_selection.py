"""Unticking items inside a source, kept as exact-path exclude patterns."""

from yabackup import selection
from yabackup.selection import CHECKED, PARTIAL, UNCHECKED


def test_escape_and_read_back_posix():
    odd = "/home/me/a*b [1]?\\c"
    pattern = selection.escape(odd, windows=False)
    assert pattern == "/home/me/a\\*b \\[1\\]\\?\\\\c"
    assert selection.literal_path(pattern, windows=False) == odd
    assert selection.escape("/home/me/Downloads", windows=False) == "/home/me/Downloads"


def test_escape_and_read_back_windows():
    pattern = selection.escape("C:\\Users\\me\\x[1]", windows=True)
    assert pattern == "C:\\Users\\me\\x[[]1]"
    assert selection.literal_path(pattern, windows=True) == "C:\\Users\\me\\x[1]"


def test_patterns_with_wildcards_or_relative_are_not_paths():
    for pattern in ("*.tmp", "**/node_modules", "/home/*/x", "/a/[ab]", "docs/x"):
        assert selection.literal_path(pattern, windows=False) is None
    assert selection.literal_path("/home/me/Downloads/", windows=False) == "/home/me/Downloads"


def test_state():
    skipped = ["/src/a"]
    assert selection.state("/src/a", skipped, windows=False) == UNCHECKED
    assert selection.state("/src/a/deep", skipped, windows=False) == UNCHECKED
    assert selection.state("/src", skipped, windows=False) == PARTIAL
    assert selection.state("/src/ab", skipped, windows=False) == CHECKED


def test_skip_replaces_lines_inside_the_folder():
    lines = ["*.tmp", "/src/a/x", "/src/b"]
    assert selection.skip("/src/a", lines, windows=False) == ["*.tmp", "/src/b", "/src/a"]


def test_include_removes_its_line_and_lines_inside():
    lines = ["*.tmp", "/src/a", "/src/b/x", "/src/b/y"]
    result = selection.include("/src/b", lines, lambda _f: [], windows=False)
    assert result == ["*.tmp", "/src/a"]


def test_include_inside_a_skipped_folder_skips_the_rest():
    tree = {"/src/a": ["/src/a/one", "/src/a/two"], "/src/a/two": ["/src/a/two/k", "/src/a/two/m"]}
    result = selection.include("/src/a/two/k", ["/src/a"], lambda f: tree[f], windows=False)
    assert result == ["/src/a/one", "/src/a/two/m"]
