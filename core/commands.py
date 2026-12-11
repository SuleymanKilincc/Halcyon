"""
Running a command the user allowed, and only that.

`tools.execute_terminal_command` asks first (core/approval.py: "Run Command"), and the window shows
the command on a card exactly as it will run, with the shell, the folder and the time limit. Then
this module runs it:

- on Windows in PowerShell, which the models write more often than cmd and which runs most cmd
  commands too; elsewhere in /bin/sh;
- with a time limit, and stoppable: the window's stop button (`cancelled`) and the time limit end
  the command together with every process it started. Killing only the shell would leave its
  children running: on Windows `shell=True` kills cmd.exe and not the program it started;
- with its output cut to a length a model can read.

Some commands are refused before anyone is asked (`refusal`). The list is not a security boundary:
a command can be spelled in many ways, and the card, where the user reads what will run, is the
boundary. It catches the plain spellings of what no voice assistant should run on a sentence:
formatting a disk, partitioning, shutting down, deleting volume shadow copies, and anything naming
Halcyon's own folder.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

# How long a command may run, and how much of its output the model gets back.
TIME_LIMIT = 60.0
OUTPUT_CHARS = 5000
# Longer than this cannot be read on a card before saying yes.
COMMAND_CHARS = 2000

SHELL = "PowerShell" if sys.platform == "win32" else "sh"

# Whole words or plain phrases, matched without case. Checked before asking: see the module text.
_REFUSED = [
    r"\bformat(?:-volume)?\s+[a-z]:", r"\bformat\.com\b", r"\bdiskpart\b", r"\bbcdedit\b", r"\bmkfs\b",
    r"\bdd\s+if=", r"\bshutdown\b", r"\breboot\b", r"\bstop-computer\b", r"\brestart-computer\b",
    r"\binit\s+[06]\b", r"\bvssadmin\b.*\bdelete\b", r"\bwbadmin\b.*\bdelete\b", r"\bcipher\s+/w\b",
    r"\bclear-disk\b", r"\binitialize-disk\b", r"\bremove-partition\b",
    r"\brm\s+-[a-z]*r[a-z]*f?\s+/(?:\s|$|\*)", r"\brm\s+-[a-z]*f[a-z]*r\s+/(?:\s|$|\*)",
    r":\(\)\s*\{\s*:\|:&\s*\};:",                       # the shell fork bomb
    r"\breg(?:\.exe)?\s+delete\s+hklm\b", r"\btakeown\b.*\b[a-z]:\\windows\b",
]
_REFUSED_RE = re.compile("|".join(_REFUSED), re.IGNORECASE | re.DOTALL)


def command_of(details: str) -> str:
    """The command a question is about: after "Command: " and up to the "Shell:" line (tools.py)."""
    text = str(details or "")
    if not text.startswith("Command: "):
        return ""
    text = text[len("Command: "):]
    return text.split("\nShell: ", 1)[0]


def refusal(command: str, protected: tuple = ()) -> str:
    """Why a command is not even asked about, or "" when it may be asked."""
    text = command or ""
    if not text.strip():
        return "the command is empty"
    if len(text) > COMMAND_CHARS:
        return f"the command is {len(text)} characters, more than a card can show to be read"
    if _REFUSED_RE.search(text):
        return "it could damage the system (formatting, partitioning, shutting down or similar)"
    folded = os.path.normcase(text.replace("/", os.sep))
    for folder in protected:
        for spelling in {str(Path(folder)), str(Path(folder).resolve())}:
            if os.path.normcase(spelling.replace("/", os.sep)) in folded:
                return "it names Halcyon's own data (the chats and the record of changes)"
    return ""


def argv(command: str) -> list[str]:
    """
    How the command is started. On Windows PowerShell's output is made UTF-8 first, or Turkish
    letters come back in the console's code page; and its exit code is passed on, or a program
    that ends with 3 is reported as 1.
    """
    if sys.platform == "win32":
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + command + "\n"
                "$halcyonOk = $?\nif ($LASTEXITCODE) { exit $LASTEXITCODE }\nif (-not $halcyonOk) { exit 1 }"]
    return ["/bin/sh", "-c", command]


def _kill_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, timeout=10)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        process.kill()
    except OSError:
        pass


def run(command: str, folder: Path | str, *, time_limit: float = TIME_LIMIT,
        cancelled: Callable[[], bool] | None = None, start: Callable[..., subprocess.Popen] = subprocess.Popen) -> str:
    """Run an allowed command and say what happened, for the model to read."""
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" \
        else {"start_new_session": True}
    try:
        process = start(argv(command), cwd=str(folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, **options)
    except OSError as exc:
        return f"❌ The command could not start: {exc}"
    chunks: list[bytes] = []
    reader = threading.Thread(target=lambda: chunks.extend(iter(lambda: process.stdout.read(4096), b"")),
                              daemon=True)
    reader.start()
    deadline, ended = time.monotonic() + time_limit, ""
    while process.poll() is None:
        if cancelled is not None and cancelled():
            ended = "stopped by the user"
            break
        if time.monotonic() >= deadline:
            ended = f"stopped after the {time_limit:g} s time limit"
            break
        time.sleep(0.05)
    if ended:
        _kill_tree(process)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    reader.join(timeout=2)
    output = b"".join(chunks).decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    if len(output) > OUTPUT_CHARS:
        output = output[:OUTPUT_CHARS] + f"\n... ({len(output) - OUTPUT_CHARS} more characters not shown)"
    if ended:
        return f"❌ The command was {ended}." + (f" Output so far:\n{output}" if output else "")
    code = process.returncode
    head = "✓ The command finished" if code == 0 else f"❌ The command failed with exit code {code}"
    return f"{head}." + (f" Output:\n{output}" if output else " It printed nothing.")
