"""Log file for troubleshooting: yabackup.log in the data folder (paths.data_dir()).

Only command lines, exit codes and restic's error output are logged. Passwords
and keys are passed to restic in the environment, which is never logged.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from yabackup import paths


def log_file() -> Path:
    return paths.data_dir() / "yabackup.log"


def setup_logging() -> Path:
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("yabackup")
    root.setLevel(logging.INFO)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(handler)
    return path
