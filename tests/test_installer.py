import bz2
import hashlib
import json
import stat
import sys

import pytest

from yabackup.restic import installer
from yabackup.restic.installer import (
    InstallError,
    check_restic,
    download_restic,
    parse_version,
)


@pytest.fixture
def no_restic(monkeypatch, tmp_path):
    """Hide any restic on PATH or in ~/.local/bin."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    return empty


def fake_restic(directory, version_line):
    if sys.platform == "win32":
        # A batch file; found on PATH through PATHEXT and runnable directly.
        script = directory / "restic.cmd"
        script.write_text(f"@echo {version_line}\r\n")
        return script
    script = directory / "restic"
    script.write_text(f"#!/bin/sh\necho '{version_line}'\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_parse_version():
    assert parse_version("restic 0.20.0 compiled with go1.27") == (0, 20, 0)
    assert parse_version("nonsense") is None


def test_missing_restic_is_reported(no_restic):
    status = check_restic()
    assert not status.ok
    assert "not found" in status.problem


def test_too_old_restic_is_reported(no_restic):
    fake_restic(no_restic, "restic 0.16.4 compiled with go1.22")
    status = check_restic()
    assert not status.ok
    assert "too old" in status.problem


def test_new_enough_restic_is_ok(no_restic, tmp_path):
    configured = fake_restic(tmp_path, "restic 0.18.1 compiled with go1.24")
    status = check_restic(str(configured))
    assert status.ok
    assert status.path == str(configured)


@pytest.fixture
def linux_amd64(as_platform, monkeypatch):
    """The .bz2 download path, whatever OS the tests run on."""
    as_platform("linux")
    monkeypatch.setattr(installer.platform, "machine", lambda: "x86_64")


def _fake_release(archive: bytes, checksum: str | None = None, host="https://github.com/"):
    name = "restic_9.9.9_" + installer.release_asset_suffix()
    files = {
        installer.RELEASE_API: json.dumps({
            "tag_name": "v9.9.9",
            "assets": [
                {"name": name, "browser_download_url": f"{host}x/{name}"},
                {"name": "SHA256SUMS", "browser_download_url": f"{host}x/SHA256SUMS"},
            ],
        }).encode(),
        f"{host}x/{name}": archive,
        f"{host}x/SHA256SUMS": (
            f"{checksum or hashlib.sha256(archive).hexdigest()}  {name}\n"
        ).encode(),
    }
    return files.__getitem__


def test_download_verifies_and_installs(tmp_path, linux_amd64):
    archive = bz2.compress(b"#!/bin/sh\necho 'restic 9.9.9'\n")
    target = download_restic(tmp_path / "bin", fetch=_fake_release(archive))
    assert target == tmp_path / "bin" / "restic"
    assert target.read_bytes().startswith(b"#!/bin/sh")
    if sys.platform != "win32":  # no execute bit on Windows
        assert target.stat().st_mode & stat.S_IXUSR


def test_download_rejects_checksum_mismatch(tmp_path, linux_amd64):
    archive = bz2.compress(b"binary")
    with pytest.raises(InstallError, match="Checksum mismatch"):
        download_restic(tmp_path, fetch=_fake_release(archive, checksum="0" * 64))
    assert not (tmp_path / "restic").exists()


def test_download_rejects_foreign_host(tmp_path, linux_amd64):
    archive = bz2.compress(b"binary")
    with pytest.raises(InstallError, match="Unexpected download location"):
        download_restic(tmp_path, fetch=_fake_release(archive, host="https://evil.example/"))
