"""Animate the tray icon with a spinning arc while backups run."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSystemTrayIcon

FRAME_COUNT = 8
FRAME_MS = 250  # ~4 fps: every frame makes the desktop redraw the tray (measured ~3% GPU at 11 fps)
SIZE = 64


def spinner_frames(base: QIcon, count: int = FRAME_COUNT) -> list[QIcon]:
    """The base icon with a rotating arc drawn around it, one icon per frame."""
    frames = []
    for index in range(count):
        pixmap = QPixmap(SIZE, SIZE)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inset = SIZE * 0.22
        base.paint(painter, int(inset), int(inset), int(SIZE - 2 * inset), int(SIZE - 2 * inset))
        pen = QPen(QColor("#2e86de"), SIZE * 0.1)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        margin = SIZE * 0.08
        rect = QRectF(margin, margin, SIZE - 2 * margin, SIZE - 2 * margin)
        start = int(-index * 360 / count * 16)  # Qt angles are 1/16 degree, clockwise < 0
        painter.drawArc(rect, start, 100 * 16)
        painter.end()
        frames.append(QIcon(pixmap))
    return frames


class TraySpinner(QObject):
    def __init__(self, tray: QSystemTrayIcon, base: QIcon, parent: QObject | None = None):
        super().__init__(parent)
        self.tray = tray
        self.base = base
        self.frames = spinner_frames(base)
        self.index = 0
        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._next_frame)

    @property
    def spinning(self) -> bool:
        return self.timer.isActive()

    def start(self) -> None:
        if not self.timer.isActive():
            self.index = 0
            self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        self.tray.setIcon(self.base)

    def _next_frame(self) -> None:
        self.tray.setIcon(self.frames[self.index])
        self.index = (self.index + 1) % len(self.frames)
