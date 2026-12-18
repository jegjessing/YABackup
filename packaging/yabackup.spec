# PyInstaller spec for YABackup. Run it through packaging/build.py, which
# downloads restic, renders the icons and sets these environment variables:
#
#   YABACKUP_RESTIC_BINARY  restic binary to bundle (required)
#   YABACKUP_ICON_DIR       folder with yabackup.icns / yabackup.ico (optional)
#
# One folder (not one file): faster start-up, and the schedulers (systemd,
# launchd, Task Scheduler) call the executable inside it directly.
# -*- mode: python -*-

import os
import re
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 (SPECPATH is set by PyInstaller)
with open(ROOT / "pyproject.toml", "rb") as handle:
    VERSION = tomllib.load(handle)["project"]["version"]

RESTIC = os.environ.get("YABACKUP_RESTIC_BINARY", "")
if not RESTIC or not Path(RESTIC).is_file():
    raise SystemExit("Set YABACKUP_RESTIC_BINARY to a restic binary (packaging/build.py does).")
ICON_DIR = Path(os.environ.get("YABACKUP_ICON_DIR", ROOT / "build" / "icons"))

if sys.platform == "win32":
    icon = ICON_DIR / "yabackup.ico"
elif sys.platform == "darwin":
    icon = ICON_DIR / "yabackup.icns"
else:
    icon = None
icon = str(icon) if icon and icon.is_file() else None

# All package data of yabackup (guides/*.md, ui/icons/*.svg, ...), whatever is
# added later. keyring finds its backends through entry points, so it needs
# its metadata; PyInstaller's own hook-keyring.py collects it and the
# keyring.backends submodules too, this just makes it explicit.
datas = collect_data_files("yabackup") + copy_metadata("keyring")

# restic goes to <_MEIPASS>/restic/restic[.exe]; yabackup.system.bundled_restic()
# looks for it there.
binaries = [(RESTIC, "restic")]

hiddenimports = [
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
    "keyring.backends.libsecret",
    "keyring.backends.chainer",
    "keyring.backends.fail",
    "keyring.backends.null",
    # SVG icons (QIcon("x.svg")) need the qsvg image plugin, which needs QtSvg
    "PySide6.QtSvg",
]

# Qt modules YABackup does not use. PyInstaller only collects what is imported,
# but listing them keeps an accidental import from pulling in ~200 MB.
excludes = [
    "tkinter", "setuptools", "pkg_resources", "distutils",  # not used at run time
    "PySide6.Qt3DAnimation", "PySide6.Qt3DCore", "PySide6.Qt3DExtras", "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic", "PySide6.Qt3DRender", "PySide6.QtBluetooth", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtDesigner", "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets", "PySide6.QtHelp", "PySide6.QtHttpServer", "PySide6.QtLocation",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtNfc", "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtPositioning",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtSensors", "PySide6.QtSerialBus", "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio", "PySide6.QtSql", "PySide6.QtStateMachine", "PySide6.QtTest",
    "PySide6.QtTextToSpeech", "PySide6.QtUiTools", "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets", "PySide6.QtWebView", "PySide6.QtCanvasPainter",
]  # fmt: skip

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

# Qt plugins drag in libraries YABackup never uses: the virtual keyboard input
# plugin pulls QtQml/QtQuick/QtVirtualKeyboard and the PDF image plugin
# QtPdf (~20 MB together). Drop the plugins and those libraries.
_UNUSED_QT = re.compile(
    r"(^|/)(lib)?Qt6?(Qml|Quick|VirtualKeyboard|Pdf)\w*(\.framework|\.dll|\.so|\.dylib|/|$)"
    r"|/qml/"
    r"|plugins/platforminputcontexts/(lib)?qtvirtualkeyboardplugin"
    r"|plugins/imageformats/(lib)?qpdf",
    re.IGNORECASE,
)


def _keep(entry) -> bool:
    return not _UNUSED_QT.search(entry[0].replace("\\", "/"))


a.binaries = [entry for entry in a.binaries if _keep(entry)]
a.datas = [entry for entry in a.datas if _keep(entry)]

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YABackup",
    console=False,  # windowed: no console window on Windows, .app on macOS
    disable_windowed_traceback=False,
    icon=icon,
    upx=False,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="YABackup",
    upx=False,
)

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="YABackup.app",
        icon=icon,
        bundle_identifier="com.yabackup.app",
        version=VERSION,
        info_plist={
            "CFBundleName": "YABackup",
            "CFBundleDisplayName": "YABackup",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSUIElement": False,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHumanReadableCopyright": "MIT License",
        },
    )
