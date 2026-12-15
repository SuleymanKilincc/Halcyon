"""
Ollama, started when it is not running.

Ollama normally starts with Windows, but it can be closed, or kept from starting, and then the
window opened to an error that asked the user to know what Ollama is. Now Halcyon starts the server
itself. A server that was already running is used and left alone. One that Halcyon started ends
with Halcyon, the model's own process with it, so closing the window gives the graphics memory back.
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

START_SECONDS = 30.0

# Why the assistant could not start, for the page to explain in the user's language.
MISSING, SILENT, NO_MODEL, OTHER = "ollama_missing", "ollama_silent", "model_missing", "other"


class StartProblem(RuntimeError):
    """The assistant cannot start, and the reason is one the user can do something about."""

    def __init__(self, reason: str, message: str, model: str = "") -> None:
        super().__init__(message)
        self.reason, self.model = reason, model


def find_ollama() -> str | None:
    """The ollama command. Right after it is installed it is not on this program's PATH yet."""
    found = shutil.which("ollama")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.is_file() else None


def answers(base_url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/api/version", timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


class OllamaServer:
    """The server at `base_url`. The last five arguments are replaced in tests."""

    def __init__(self, base_url: str, *, find=find_ollama, answers=answers,  # noqa: ANN001
                 popen=subprocess.Popen, sleep=time.sleep, clock=time.monotonic) -> None:
        self.base_url = base_url.rstrip("/")
        self._find, self._answers, self._popen, self._sleep, self._clock = find, answers, popen, sleep, clock
        self._process: subprocess.Popen | None = None
        self._job = None

    def ensure(self) -> None:
        """Return once the server answers, starting it if need be. Raises StartProblem."""
        if self._answers(self.base_url):
            return
        address = urlparse(self.base_url)
        if address.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise StartProblem(SILENT, f"Ollama does not answer at {self.base_url}.")     # not ours to start
        command = self._find()
        if command is None:
            raise StartProblem(MISSING, "Ollama, the program that runs the models, is not installed.")
        self._start(command, f"127.0.0.1:{address.port or 11434}")
        deadline = self._clock() + START_SECONDS
        while self._clock() < deadline:
            if self._answers(self.base_url):
                return
            if self._process.poll() is not None:
                break           # it ended by itself: another server may have taken the address first
            self._sleep(0.25)
        if self._answers(self.base_url):
            return
        self.close()
        raise StartProblem(SILENT, "Ollama was started but does not answer.")

    def _start(self, command: str, address: str) -> None:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        job = None
        if sys.platform == "win32":
            from core.commands import _Job

            try:
                job = _Job()          # Windows ends the server even if Halcyon is killed
            except OSError:
                job = None
        try:
            self._process = self._popen([command, "serve"], env={**os.environ, "OLLAMA_HOST": address},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, creationflags=flags)
        except OSError as exc:
            if job is not None:
                job.close()
            raise StartProblem(SILENT, f"Ollama could not be started: {exc}") from exc
        if job is not None and not job.add(self._process):
            job.close()
            job = None
        self._job = job
        atexit.register(self.close)

    def close(self) -> None:
        """End the server if Halcyon started it, with the model it is running."""
        process, job = self._process, self._job
        self._process = self._job = None
        if process is None:
            return
        atexit.unregister(self.close)
        if job is not None:
            job.end()
            job.close()
        elif process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
