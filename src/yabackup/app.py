"""Create the QApplication and main window."""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from yabackup import APP_NAME, __version__, system
from yabackup.config import ConfigStore
from yabackup.history import HistoryStore
from yabackup.logs import setup_logging
from yabackup.scheduler import default_scheduler
from yabackup.secrets import KeyringSecretStore, SecretError


def build_window(secrets=None):
    from yabackup.ui import theme
    from yabackup.ui.main_window import MainWindow
    from yabackup.ui.state import AppState

    state = AppState(
        ConfigStore(), HistoryStore(), secrets or KeyringSecretStore(), default_scheduler()
    )
    theme.apply(state.config.settings.theme)  # style, palette and sheet before any widget
    return MainWindow(state)


def keyring_problem_text() -> str:
    """Explain a keyring failure in terms of this operating system."""
    if system.IS_MACOS:
        where = "the macOS Keychain"
    elif system.IS_WINDOWS:
        where = "Windows Credential Manager"
    else:
        where = ("a Secret Service keyring (GNOME Keyring, KeePassXC) or KWallet; "
                 "make sure one is installed and unlocked")
    return (f"No usable keyring found. YABackup keeps repository passwords in {where}, "
            "but could not use it.")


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
        QMessageBox.critical(None, APP_NAME, f"{keyring_problem_text()}\n\n{exc}")
        return 1
    show_initial_window(window, minimized)
    QTimer.singleShot(0, window.check_restic_on_startup)
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_gui(sys.argv))
