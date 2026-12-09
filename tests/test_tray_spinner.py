from PySide6.QtWidgets import QApplication, QStyle, QSystemTrayIcon

from yabackup.ui.tray_spinner import FRAME_COUNT, TraySpinner, spinner_frames


def _base_icon():
    return QApplication.style().standardIcon(QStyle.StandardPixmap.SP_DriveHDIcon)


def test_frames_differ(qapp):
    frames = spinner_frames(_base_icon())
    assert len(frames) == FRAME_COUNT
    first, second = (f.pixmap(64).toImage() for f in frames[:2])
    assert first != second


def test_spinner_animates_and_restores_icon(qtbot):
    base = _base_icon()
    tray = QSystemTrayIcon(base)
    spinner = TraySpinner(tray, base)
    spinner.start()
    assert spinner.spinning
    qtbot.waitUntil(lambda: spinner.index > 2, timeout=5000)
    spinner.stop()
    assert not spinner.spinning
    assert tray.icon().cacheKey() == base.cacheKey()
