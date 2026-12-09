"""Run restic as a subprocess, stream its JSON events, support cancel."""

from __future__ import annotations

import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from yabackup.restic.commands import Invocation, scrubbed_environment
from yabackup.restic.parser import (
    Event,
    Excluded,
    ExitError,
    ItemError,
    Progress,
    Verbose,
    parse_event,
)

EventCallback = Callable[[Event], None]
log = logging.getLogger(__name__)
_NOT_KEPT = (Progress, Verbose, Excluded)

# restic exit codes (https://restic.readthedocs.io/en/stable/075_scripting.html)
EXIT_OK = 0
EXIT_FATAL = 1
EXIT_PARTIAL = 3  # backup: some source files could not be read
EXIT_NO_REPO = 10
EXIT_LOCKED = 11
EXIT_WRONG_PASSWORD = 12
EXIT_INTERRUPTED = 130


class ResticNotFound(RuntimeError):
    pass


def find_restic(configured: str = "") -> str:
    """Locate the restic binary: configured path, then PATH."""
    candidates = [configured] if configured else []
    candidates.append(shutil.which("restic") or "")
    candidates.append(str(Path.home() / ".local" / "bin" / "restic"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise ResticNotFound(
        "restic was not found. Use 'Download and install' in YABackup, "
        "or set the path to restic 0.17+ in Settings."
    )


def restic_version(binary: str) -> str:
    result = subprocess.run(
        [binary, "version"], capture_output=True, text=True, timeout=15, check=False
    )
    return result.stdout.strip() or result.stderr.strip()


@dataclass
class Result:
    exit_code: int
    stdout: str
    stderr: str
    cancelled: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.exit_code == EXIT_OK and not self.cancelled

    @property
    def partial(self) -> bool:
        return self.exit_code == EXIT_PARTIAL

    def error_message(self) -> str:
        if self.cancelled:
            return "Cancelled."
        details = "\n".join(self.errors) or self.stderr.strip()
        explained = _EXIT_MESSAGES.get(self.exit_code)
        if not explained and _looks_like_missing_repository(details):
            explained = _EXIT_MESSAGES[EXIT_NO_REPO]  # restic < 0.17 exits with 1 here
        if explained and details:
            return f"{explained}\n\n{details}"
        return explained or details or f"restic exited with code {self.exit_code}"


def _mask_credentials(url: str) -> str:
    """Hide user:password@ in URLs before logging them."""
    return re.sub(r"//[^/@:]+:[^/@]+@", "//***:***@", url)


def _looks_like_missing_repository(text: str) -> bool:
    text = text.lower()
    return "unable to open config file" in text or "repository does not exist" in text


_EXIT_MESSAGES = {
    EXIT_PARTIAL: "Backup finished, but some files could not be read.",
    EXIT_NO_REPO: (
        "No repository was found at this location. Check the path, or initialize "
        "the repository on the Repositories page."
    ),
    EXIT_LOCKED: "The repository is locked by another restic process.",
    EXIT_WRONG_PASSWORD: "Wrong repository password.",
}


class ResticCommandError(RuntimeError):
    def __init__(self, result: Result) -> None:
        super().__init__(result.error_message())
        self.result = result


class ResticProcess:
    """One restic invocation. Thread safe cancel()."""

    def __init__(self, binary: str, global_options: list[str], invocation: Invocation) -> None:
        self.argv = [binary, *global_options, *invocation.args]
        self.invocation = invocation
        self._process: subprocess.Popen[str] | None = None
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()
        process = self._process
        if process and process.poll() is None:
            # SIGINT lets restic remove its lock and stop cleanly.
            process.send_signal(signal.SIGINT)
            threading.Timer(15, self._kill_if_running).start()

    def _kill_if_running(self) -> None:
        process = self._process
        if process and process.poll() is None:
            process.kill()

    def run(self, on_event: EventCallback | None = None) -> Result:
        env = scrubbed_environment(dict(os.environ))
        env.update(self.invocation.env)
        if self._cancelled.is_set():
            return Result(EXIT_INTERRUPTED, "", "", cancelled=True)
        repository = _mask_credentials(self.invocation.env.get("RESTIC_REPOSITORY", ""))
        log.info("run: %s  (repository: %s)", shlex.join(self.argv), repository)
        self._process = subprocess.Popen(
            self.argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        if self._cancelled.is_set():  # cancel arrived while starting
            self.cancel()
        stderr_lines: list[str] = []
        reader = threading.Thread(
            target=self._drain, args=(self._process.stderr, stderr_lines, on_event), daemon=True
        )
        reader.start()
        stdout_lines: list[str] = []
        errors: list[str] = []
        assert self._process.stdout is not None
        for line in self._process.stdout:
            if not self.invocation.streaming:
                stdout_lines.append(line)
                continue
            event = parse_event(line)
            if event is None:
                continue
            if not isinstance(event, _NOT_KEPT):  # per-file lines can be millions
                stdout_lines.append(line)
            _collect_error(event, errors)
            if on_event:
                on_event(event)
        exit_code = self._process.wait()
        reader.join(timeout=5)
        for line in stderr_lines:
            event = parse_event(line)
            if event is not None:
                _collect_error(event, errors)
        result = Result(
            exit_code=exit_code,
            stdout="".join(stdout_lines),
            stderr="".join(stderr_lines),
            cancelled=self._cancelled.is_set(),
            errors=errors,
        )
        if result.ok or result.partial:
            log.info("exit %s: %s", exit_code, self.invocation.args[0])
        else:
            log.warning("exit %s: %s\n%s", exit_code, self.invocation.args[0],
                        (result.stderr.strip() or "\n".join(errors))[-4000:])
        return result

    @staticmethod
    def _drain(stream, sink: list[str], on_event: EventCallback | None) -> None:
        for line in stream:
            sink.append(line)
            event = parse_event(line)
            if on_event and isinstance(event, ItemError):
                on_event(event)


def _collect_error(event: Event, errors: list[str]) -> None:
    if isinstance(event, ExitError):
        errors.append(event.message)
    elif isinstance(event, ItemError):
        errors.append(f"{event.item}: {event.message}" if event.item else event.message)
