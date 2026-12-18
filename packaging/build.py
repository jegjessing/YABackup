#!/usr/bin/env python3
"""Build a self-contained YABackup installer zip for this computer's OS and CPU.

Run it with the project's virtual environment, which must have PyInstaller:

    python3 -m venv .venv
    .venv/bin/pip install -e '.[dev]' pyinstaller
    .venv/bin/python packaging/build.py

The steps:

1. Download the official restic release for this platform from GitHub,
   check it against the release's SHA256SUMS and cache it in
   build/restic-cache/ (or use --restic-binary).
2. Render the app icons from packaging/icons/yabackup.svg with Qt
   (PNG sizes, plus .icns on macOS and .ico on Windows).
3. Run PyInstaller with packaging/yabackup.spec (one folder, windowed).
4. Put the app, the install and uninstall scripts, INSTALL.txt and the
   licences in dist/YABackup-<version>-<os>-<arch>.zip and print its SHA256.

The user of the zip needs nothing else: Python, Qt and restic are inside.
"""

from __future__ import annotations

import argparse
import bz2
import hashlib
import os
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
BUILD = ROOT / "build"
DIST = ROOT / "dist"

DEFAULT_RESTIC_VERSION = "0.20.0"
RELEASE_URL = "https://github.com/restic/restic/releases/download/v{version}/{name}"
LICENSE_URL = "https://raw.githubusercontent.com/restic/restic/v{version}/LICENSE"
USER_AGENT = "yabackup-build"

PNG_SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
# macOS .iconset file name -> pixel size
ICONSET = {
    "icon_16x16.png": 16,
    "icon_16x16@2x.png": 32,
    "icon_32x32.png": 32,
    "icon_32x32@2x.png": 64,
    "icon_128x128.png": 128,
    "icon_128x128@2x.png": 256,
    "icon_256x256.png": 256,
    "icon_256x256@2x.png": 512,
    "icon_512x512.png": 512,
    "icon_512x512@2x.png": 1024,
}


class BuildError(RuntimeError):
    pass


# --------------------------------------------------------------------------- host


def host_os() -> str:
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    raise BuildError(f"Unsupported build platform: {sys.platform}")


def host_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "x86_64"
    if machine in ("arm64", "aarch64"):
        return "arm64"
    raise BuildError(f"Unsupported CPU architecture: {platform.machine()}")


def project_version() -> str:
    with open(ROOT / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def log(message: str) -> None:
    print(f"==> {message}", flush=True)


# --------------------------------------------------------------------------- restic


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def _cached(path: Path, url: str) -> bytes:
    if not path.is_file():
        log(f"Downloading {url}")
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _fetch(url)
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    return path.read_bytes()


def restic_asset(version: str, os_name: str, arch: str) -> str:
    goos = {"linux": "linux", "macos": "darwin", "windows": "windows"}[os_name]
    goarch = {"x86_64": "amd64", "arm64": "arm64"}[arch]
    suffix = "zip" if os_name == "windows" else "bz2"
    return f"restic_{version}_{goos}_{goarch}.{suffix}"


def expected_sha256(sums: str, name: str) -> str:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    raise BuildError(f"{name} is not listed in SHA256SUMS")


def fetch_restic(version: str, os_name: str, arch: str) -> Path:
    """Download, verify and unpack restic; return the path of the binary."""
    cache = BUILD / "restic-cache" / version
    name = restic_asset(version, os_name, arch)
    sums = _cached(cache / "SHA256SUMS", RELEASE_URL.format(version=version, name="SHA256SUMS"))
    data = _cached(cache / name, RELEASE_URL.format(version=version, name=name))
    want = expected_sha256(sums.decode(), name)
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        (cache / name).unlink()
        raise BuildError(f"SHA256 mismatch for {name}: expected {want}, got {got}")
    log(f"Verified {name} (sha256 {got})")

    exe = "restic.exe" if os_name == "windows" else "restic"
    target = cache / f"{os_name}-{arch}" / exe
    target.parent.mkdir(parents=True, exist_ok=True)
    if os_name == "windows":
        with zipfile.ZipFile(cache / name) as archive:
            members = [m for m in archive.namelist() if m.lower().endswith(".exe")]
            if len(members) != 1:
                raise BuildError(f"Expected one .exe in {name}, found {members}")
            target.write_bytes(archive.read(members[0]))
    else:
        target.write_bytes(bz2.decompress(data))
        target.chmod(0o755)
    return target


def fetch_restic_license(version: str) -> Path:
    path = BUILD / "restic-cache" / version / "LICENSE"
    _cached(path, LICENSE_URL.format(version=version))
    return path


def check_restic(binary: Path) -> str:
    result = subprocess.run(
        [str(binary), "version"], capture_output=True, text=True, timeout=30, check=False
    )
    text = (result.stdout or result.stderr).strip()
    if result.returncode != 0 or not text.startswith("restic "):
        raise BuildError(f"{binary} does not run: {text}")
    return text


# --------------------------------------------------------------------------- icons


def render_pngs(svg: Path, out_dir: Path, sizes) -> dict[int, Path]:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise BuildError(f"Qt could not read {svg}")
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for size in sorted(set(sizes)):
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        renderer.render(painter)
        painter.end()
        path = out_dir / f"yabackup-{size}.png"
        if not image.save(str(path), "PNG"):
            raise BuildError(f"Could not write {path}")
        result[size] = path
    return result


def write_ico(pngs: dict[int, Path], target: Path) -> None:
    """Write a Windows .ico whose entries are PNG images (Vista and later)."""
    images = [(size, pngs[size].read_bytes()) for size in ICO_SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        dim = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    target.write_bytes(header + entries + blobs)


def write_icns(pngs: dict[int, Path], target: Path) -> None:
    iconset = target.with_suffix(".iconset")
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    for name, size in ICONSET.items():
        shutil.copy2(pngs[size], iconset / name)
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(target)], check=True)
    shutil.rmtree(iconset)


def build_icons(os_name: str) -> Path:
    out = BUILD / "icons"
    shutil.rmtree(out, ignore_errors=True)
    pngs = render_pngs(PACKAGING / "icons" / "yabackup.svg", out / "png", PNG_SIZES)
    if os_name == "macos":
        write_icns(pngs, out / "yabackup.icns")
    if os_name == "windows":
        write_ico(pngs, out / "yabackup.ico")
    log(f"Icons rendered into {out}")
    return out


# --------------------------------------------------------------------------- PyInstaller


def run_pyinstaller(restic: Path, icons: Path) -> Path:
    work = BUILD / "pyinstaller"
    shutil.rmtree(work, ignore_errors=True)
    env = dict(os.environ)
    env["YABACKUP_RESTIC_BINARY"] = str(restic)
    env["YABACKUP_ICON_DIR"] = str(icons)
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(work / "dist"), "--workpath", str(work / "work"),
        str(PACKAGING / "yabackup.spec"),
    ]  # fmt: skip
    log("Running PyInstaller")
    subprocess.run(command, check=True, env=env, cwd=ROOT)
    return work / "dist"


# --------------------------------------------------------------------------- staging


def _crlf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def _copy_text(source: Path, target: Path, *, windows: bool = False, executable: bool = False,
               **values: str) -> None:  # fmt: skip
    text = source.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    if windows:
        target.write_bytes(_crlf(text).encode("utf-8"))
    else:
        target.write_text(text, encoding="utf-8", newline="\n")
    if executable:
        target.chmod(0o755)


def stage(os_name: str, version: str, restic_version: str, app_dist: Path, icons: Path,
          restic_license: Path, stage_dir: Path) -> None:  # fmt: skip
    shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True)
    values = {"VERSION": version, "RESTIC_VERSION": restic_version}
    platform_dir = PACKAGING / os_name
    is_windows = os_name == "windows"

    if os_name == "macos":
        # ditto keeps the bundle's symlinks and code signature intact
        subprocess.run(
            ["ditto", str(app_dist / "YABackup.app"), str(stage_dir / "YABackup.app")], check=True
        )
        scripts = ["install.command", "uninstall.command"]
    elif os_name == "linux":
        shutil.copytree(app_dist / "YABackup", stage_dir / "YABackup", symlinks=True)
        scripts = ["install.sh", "uninstall.sh"]
        share = stage_dir / "YABackup" / "share"
        share.mkdir()
        _copy_text(PACKAGING / "yabackup.desktop", share / "yabackup.desktop")
        shutil.copy2(PACKAGING / "icons" / "yabackup.svg", share / "yabackup.svg")
        for size in (16, 24, 32, 48, 64, 128, 256, 512):
            shutil.copy2(icons / "png" / f"yabackup-{size}.png", share / f"yabackup-{size}.png")
    else:
        shutil.copytree(app_dist / "YABackup", stage_dir / "YABackup")
        scripts = ["install.ps1", "install.cmd", "uninstall.ps1", "uninstall.cmd"]

    for name in scripts:
        _copy_text(platform_dir / name, stage_dir / name, windows=is_windows,
                   executable=not is_windows, **values)  # fmt: skip
    _copy_text(platform_dir / "INSTALL.txt", stage_dir / "INSTALL.txt", windows=is_windows,
               **values)  # fmt: skip
    _copy_text(ROOT / "LICENSE", stage_dir / "LICENSE.txt", windows=is_windows)
    _copy_text(restic_license, stage_dir / "LICENSE-restic.txt", windows=is_windows)


def zip_stage(os_name: str, stage_dir: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    if os_name == "macos":
        subprocess.run(
            ["ditto", "-c", "-k", "--keepParent", str(stage_dir), str(target)], check=True
        )
        return
    # Keep Unix permissions and symlinks, so the Linux app runs after `unzip`.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage_dir.rglob("*")):
            arcname = path.relative_to(stage_dir.parent).as_posix()
            st = path.lstat()
            if stat.S_ISLNK(st.st_mode):
                info = zipfile.ZipInfo(arcname)
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, os.readlink(path))
            elif path.is_dir():
                continue
            else:
                info = zipfile.ZipInfo.from_file(path, arcname)
                info.compress_type = zipfile.ZIP_DEFLATED
                if os_name != "windows":
                    info.create_system = 3
                    info.external_attr = (stat.S_IFREG | stat.S_IMODE(st.st_mode)) << 16
                with open(path, "rb") as handle:
                    archive.writestr(info, handle.read(), compresslevel=9)


def tree_size(path: Path) -> int:
    return sum(p.lstat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mib(size: int) -> str:
    return f"{size / (1 << 20):.1f} MiB"


# --------------------------------------------------------------------------- main


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build a self-contained YABackup installer zip (app + Python + Qt + restic) "
            "for the OS and CPU of THIS computer. PyInstaller cannot cross-compile: build "
            "the Linux zip on Linux, the macOS zips on an Apple Silicon and an Intel Mac, "
            "and the Windows zip on Windows (the GitHub Actions workflow build.yml does all four)."
        ),
    )
    parser.add_argument(
        "--restic-version",
        default=DEFAULT_RESTIC_VERSION,
        help="restic release to bundle (default: %(default)s); its licence is included too",
    )
    parser.add_argument(
        "--restic-binary",
        type=Path,
        help="bundle this local restic binary instead of downloading the release",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        os_name, arch, version = host_os(), host_arch(), project_version()
        log(f"Building YABackup {version} for {os_name}-{arch}")

        if args.restic_binary:
            restic = args.restic_binary.resolve()
            if not restic.is_file():
                raise BuildError(f"{restic} does not exist")
        else:
            restic = fetch_restic(args.restic_version, os_name, arch)
        log(f"Bundling {check_restic(restic)}")
        restic_license = fetch_restic_license(args.restic_version)

        icons = build_icons(os_name)
        app_dist = run_pyinstaller(restic, icons)
        app = app_dist / ("YABackup.app" if os_name == "macos" else "YABackup")
        app_size = tree_size(app)

        name = f"YABackup-{version}-{os_name}-{arch}"
        stage_dir = BUILD / "stage" / name
        stage(os_name, version, args.restic_version, app_dist, icons, restic_license, stage_dir)
        target = DIST / f"{name}.zip"
        zip_stage(os_name, stage_dir, target)
        digest = sha256_file(target)
        (DIST / f"{name}.zip.sha256").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    except (BuildError, subprocess.CalledProcessError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print()
    print(f"App:     {app}  ({mib(app_size)} unpacked)")
    print(f"Zip:     {target}  ({mib(target.stat().st_size)})")
    print(f"SHA256:  {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
