"""Create the QApplication and main window."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from yabackup import APP_NAME, __version__
from yabackup.config import ConfigStore
from yabackup.history import HistoryStore
from yabackup.logs import setup_logging
from yabackup.scheduler import SystemdScheduler
from yabackup.secrets import KeyringSecretStore, SecretError


def build_window(secrets=None):
    from yabackup.ui import theme
    from yabackup.ui.main_window import MainWindow
    from yabackup.ui.state import AppState

    state = AppState(
        ConfigStore(), HistoryStore(), secrets or KeyringSecretStore(), SystemdScheduler()
    )
    theme.apply(state.config.settings.theme)  # style, palette and sheet before any widget
    return MainWindow(state)


def show_initial_window(window, minimized: bool) -> None:
    """Show the window, unless starting minimized and a tray icon can bring it back."""
    if minimized and window.tray:
        return
    window.show()


def run_gui(argv: list[str], minimized: bool = False) -> int:
    setup_logging()
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("yabackup")
    app.setQuitOnLastWindowClosed(False)  # tray keeps us alive
    try:
        window = build_window()
    except SecretError as exc:
        QMessageBox.critical(None, APP_NAME, f"No usable keyring found.\n\n{exc}")
        return 1
    show_initial_window(window, minimized)
    QTimer.singleShot(0, window.check_restic_on_startup)
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_gui(sys.argv))
