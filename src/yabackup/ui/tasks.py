"""Run blocking restic work on a thread pool and report back via signals."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from yabackup.restic.client import CancelToken

log = logging.getLogger(__name__)


class TaskSignals(QObject):
    event = Signal(object)  # restic parser events
    stage = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class Task(QRunnable):
    """Wraps `work(task)`; work can call task.emit_event/emit_stage."""

    def __init__(self, work: Callable[[Task], Any]) -> None:
        super().__init__()
        self.work = work
        self.signals = TaskSignals()
        self.cancel_token = CancelToken()
        self.important = False
        self.setAutoDelete(False)  # the owner keeps a reference until finished

    def emit_event(self, event: object) -> None:
        self.signals.event.emit(event)

    def emit_stage(self, text: str) -> None:
        self.signals.stage.emit(text)

    def cancel(self) -> None:
        self.cancel_token.cancel()

    def run(self) -> None:  # executed in a pool thread
        try:
            result = self.work(self)
        except Exception as exc:  # noqa: BLE001 - report every failure to the UI
            message = str(exc) or exc.__class__.__name__
            if not isinstance(exc, (RuntimeError, ValueError, OSError, KeyError)):
                message += "\n\n" + traceback.format_exc()
            log.warning("task failed: %s", message)
            self.signals.failed.emit(message)
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()


class TaskRunner(QObject):
    """Starts tasks and keeps them alive until they finish."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(6)
        self._running: set[Task] = set()

    def start(
        self,
        work: Callable[[Task], Any],
        on_success: Callable[[Any], None] | None = None,
        on_failure: Callable[[str], None] | None = None,
        important: bool = False,
    ) -> Task:
        """important: a backup or restore the user should not lose by quitting."""
        task = Task(work)
        task.important = important
        if on_success:
            task.signals.succeeded.connect(on_success)
        if on_failure:
            task.signals.failed.connect(on_failure)
        task.signals.finished.connect(lambda: self._running.discard(task))
        self._running.add(task)
        self.pool.start(task)
        return task

    def cancel_all(self) -> None:
        for task in list(self._running):
            task.cancel()

    def wait(self, msecs: int = 30000) -> bool:
        return self.pool.waitForDone(msecs)

    def is_running(self, task: Task) -> bool:
        return task in self._running

    @property
    def busy(self) -> bool:
        """True while a backup or restore runs (quick lookups don't count)."""
        return any(task.important for task in self._running)
