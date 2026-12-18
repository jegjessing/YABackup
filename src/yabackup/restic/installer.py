"""Check the installed restic and download the official release if needed."""

from __future__ import annotations

import bz2
import hashlib
import io
import json
import os
import platform
import re
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from yabackup import system
from yabackup.restic.process import (
    ResticNotFound,
    default_install_dir,
    find_restic,
    restic_executable_name,
    restic_version,
)

MIN_VERSION = (0, 17, 0)
RELEASE_API = "https://api.github.com/repos/restic/restic/releases/latest"
USER_AGENT = "yabackup-restic-installer"

_ARCHITECTURES = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "armv7l": "arm",
    "i686": "386",
    "i386": "386",
    "x86": "386",
}

Fetch = Callable[[str], bytes]


class InstallError(RuntimeError):
    pass


@dataclass
class ResticStatus:
    path: str = ""
    version: str = ""
    problem: str = ""  # empty when restic is usable

    @property
    def ok(self) -> bool:
        return not self.problem


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"restic (\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(part) for part in match.groups()) if match else None  # type: ignore


def check_restic(configured: str = "") -> ResticStatus:
    """Is a usable (new enough) restic available?"""
    try:
        path = find_restic(configured)
        version_text = restic_version(path)
    except (ResticNotFound, OSError) as exc:
        return ResticStatus(problem=f"restic was not found. {_short(exc)}")
    version = parse_version(version_text)
    if version is None:
        return ResticStatus(path, version_text, f"Could not read the restic version: {path}")
    if version < MIN_VERSION:
        needed = ".".join(map(str, MIN_VERSION))
        found = ".".join(map(str, version))
        return ResticStatus(
            path, version_text, f"restic {found} at {path} is too old; {needed} or newer is needed."
        )
    return ResticStatus(path, version_text)


def _short(exc: Exception) -> str:
    return "" if isinstance(exc, ResticNotFound) else str(exc)


def install_path() -> Path:
    """The file 'Download and install' writes."""
    return default_install_dir() / restic_executable_name()


def release_asset_suffix() -> str:
    """e.g. 'linux_amd64.bz2' or 'windows_amd64.zip' for this machine."""
    if system.IS_LINUX:
        name, extension = "linux", "bz2"
    elif system.IS_MACOS:
        name, extension = "darwin", "bz2"
    elif system.IS_WINDOWS:
        name, extension = "windows", "zip"
    else:
        raise InstallError("Automatic download is only supported on Linux, macOS and Windows.")
    arch = _ARCHITECTURES.get(platform.machine().lower())
    if not arch:
        raise InstallError(f"Unsupported CPU architecture: {platform.machine()}")
    return f"{name}_{arch}.{extension}"


def can_download() -> bool:
    try:
        release_asset_suffix()
    except InstallError:
        return False
    return True


def _http_fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:  # https only
        return response.read()


def download_restic(install_dir: Path | None = None, fetch: Fetch = _http_fetch) -> Path:
    """Download the latest official restic release, verify SHA256, install it."""
    install_dir = install_dir or default_install_dir()
    suffix = release_asset_suffix()
    release = json.loads(fetch(RELEASE_API))
    assets = {asset["name"]: asset["browser_download_url"] for asset in release.get("assets", [])}
    name = next((n for n in assets if n.startswith("restic_") and n.endswith(suffix)), None)
    if not name or "SHA256SUMS" not in assets:
        raise InstallError(f"No restic download for {suffix} in release {release.get('tag_name')}.")
    for url in (assets[name], assets["SHA256SUMS"]):
        if not url.startswith("https://github.com/"):
            raise InstallError(f"Unexpected download location: {url}")

    expected = _expected_checksum(fetch(assets["SHA256SUMS"]).decode(), name)
    archive = fetch(assets[name])
    if hashlib.sha256(archive).hexdigest() != expected:
        raise InstallError("Checksum mismatch: the download is corrupt or was tampered with.")
    binary = _unpack(name, archive)

    install_dir.mkdir(parents=True, exist_ok=True)
    target = install_dir / restic_executable_name()
    temporary = install_dir / ".restic.download"
    temporary.write_bytes(binary)
    temporary.chmod(0o755)
    os.replace(temporary, target)
    return target


def _unpack(name: str, archive: bytes) -> bytes:
    """The restic binary from a release asset (.bz2, or .zip on Windows).

    The Windows .zip holds a single restic_<version>_windows_<arch>.exe.
    """
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                executables = [n for n in bundle.namelist()
                               if n.startswith("restic") and n.endswith(".exe") and "/" not in n]
                if len(executables) != 1:
                    raise InstallError(f"{name} does not contain exactly one restic .exe.")
                return bundle.read(executables[0])
        return bz2.decompress(archive)
    except (OSError, zipfile.BadZipFile) as exc:
        raise InstallError(f"Could not unpack {name}: {exc}") from exc


def _expected_checksum(sums: str, name: str) -> str:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    raise InstallError(f"{name} is not listed in SHA256SUMS.")
