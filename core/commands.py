"""
Running a command the user allowed, and only that.

`tools.execute_terminal_command` asks first (core/approval.py: "Run Command"), and the window shows
the command on a card exactly as it will run, with the shell, the folder and the time limit. Then
this module runs it:

- on Windows in PowerShell, which the models write more often than cmd and which runs most cmd
  commands too; elsewhere in /bin/sh. The command is handed to PowerShell as data, not pasted into
  a script of Halcyon's own, so it is parsed exactly as written (found in review: a `param` block
  or a trailing backtick changed meaning inside a wrapper);
- with a time limit, and stoppable: the stop button, closing the window and the time limit end the
  command together with every process it started. When the command ends by itself, what it left
  running in the background ends too: a command cannot leave programs behind. On Windows the
  processes are held in a job object, which Windows also ends if Halcyon itself dies;
- with its output cut to a length a model can read, and never held whole in memory.

Some commands are refused before anyone is asked (`refusal`). The list is not a security boundary:
a command can be spelled in many ways, and the card, where the user reads what will run, is the
boundary. It catches the plain spellings of what no voice assistant should run on a sentence
(formatting a disk, partitioning, shutting down, deleting volume shadow copies), anything naming
Halcyon's own folder, and text the card could show differently from what runs.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable

WINDOWS = sys.platform == "win32"

# How long a command may run, and how much of its output the model gets back. The whole result,
# with its first line and the note about what was cut, fits the tool loop's limit
# (core/llm.py TOOL_RESULT_CHARS), so the model never loses the note (found in review).
TIME_LIMIT = 60.0
OUTPUT_CHARS = 3800
# Output kept in memory while the command runs: enough bytes for OUTPUT_CHARS characters in any
# encoding. The rest is read and counted, so a chatty build cannot fill the app's memory.
_KEPT_BYTES = OUTPUT_CHARS * 4
# Longer than this cannot be read on a card before saying yes.
COMMAND_CHARS = 2000

SHELL = "PowerShell" if WINDOWS else "sh"

# Whole words or plain phrases, matched without case. Checked before asking: see the module text.
_REFUSED = [
    r"\bformat\s+[a-z]:", r"\bformat-volume\b", r"\bformat\.com\b", r"\bdiskpart\b", r"\bbcdedit\b",
    r"\bmkfs\b", r"\bdd\s+if=", r"\bshutdown\b", r"\breboot\b", r"\bstop-computer\b",
    r"\brestart-computer\b", r"\binit\s+[06]\b", r"\bvssadmin\b.*\bdelete\b", r"\bwbadmin\b.*\bdelete\b",
    r"\bcipher\s+/w\b", r"\bclear-disk\b", r"\binitialize-disk\b", r"\bremove-partition\b",
    r"\brm\s+-[a-z]*r[a-z]*f?\s+/(?:\s|$|\*)", r"\brm\s+-[a-z]*f[a-z]*r\s+/(?:\s|$|\*)",
    r":\(\)\s*\{\s*:\|:&\s*\};:",                       # the shell fork bomb
    r"\breg(?:\.exe)?\s+delete\s+hklm\b", r"\btakeown\b.*\b[a-z]:\\windows\b",
]
_REFUSED_RE = re.compile("|".join(_REFUSED), re.IGNORECASE | re.DOTALL)

# The lines tools.py writes after the command, in this order.
_FACTS = ("Shell: ", "Folder: ", "Time limit: ")


def details_of(command: str, folder: Path | str) -> str:
    """The question's text: the command first, then what it runs in (read back by `command_of`)."""
    return (f"Command: {command}\n{_FACTS[0]}{SHELL}\n{_FACTS[1]}{folder}\n"
            f"{_FACTS[2]}{TIME_LIMIT:g} s")


def command_of(details: str) -> str:
    """
    The command a question is about. The facts are the last three lines, written by
    `details_of`, so a command that holds a line starting with "Shell: " is read whole (found in
    review). Text in any other shape gives "", which is refused as empty.
    """
    text = str(details or "")
    if not text.startswith("Command: "):
        return ""
    parts = text[len("Command: "):].rsplit("\n", len(_FACTS))
    if len(parts) != len(_FACTS) + 1 or not all(line.startswith(fact) for line, fact in zip(parts[1:], _FACTS)):
        return ""
    return parts[0]


def facts_of(details: str) -> str:
    """The question's text without the command: shown apart from it on the card."""
    command = command_of(details)
    return str(details)[len("Command: ") + len(command) + 1:] if command else ""


def _hidden(text: str) -> str:
    """The first character the card would not show as itself: text-direction marks, controls."""
    for char in text:
        if char in "\n\t":
            continue
        if unicodedata.category(char) in ("Cf", "Cc", "Co", "Cs") or char in "  ":
            return f"U+{ord(char):04X}"
    return ""


def refusal(command: str, protected: tuple = ()) -> str:
    """Why a command is not even asked about, or "" when it may be asked."""
    text = command or ""
    if not text.strip():
        return "the command is empty"
    if len(text) > COMMAND_CHARS:
        return f"the command is {len(text)} characters, more than a card can show to be read"
    hidden = _hidden(text.replace("\r\n", "\n"))
    if hidden:
        # A right-to-left mark can make the card show the command in another order than it runs.
        return f"it holds a character the card cannot show as itself ({hidden})"
    if _REFUSED_RE.search(text):
        return "it could damage the system (formatting, partitioning, shutting down or similar)"
    folded = os.path.normcase(text.replace("/", os.sep))
    for folder in protected:
        for spelling in {str(Path(folder)), str(Path(folder).resolve())}:
            if os.path.normcase(spelling.replace("/", os.sep)) in folded:
                return "it names Halcyon's own data (the chats and the record of changes)"
    return ""


# PowerShell runs this, and it runs the command from an environment variable. Output is made
# UTF-8, or Turkish letters come back in the console's code page.
#
# The command is parsed alone first, so a trailing backtick or an unclosed bracket is an error of
# its own and cannot join anything of Halcyon's. Only a command that parses whole gets one more
# line, which records whether its last step succeeded: `$?` read after the command's script block
# says only that the block ran (measured: "cmd /c exit 3" was reported as finished). A script with
# begin/process/end blocks cannot take that line; it runs as written, and only a stopping error
# counts as failing. The exit code is 0 when the last step succeeded, even after an earlier program
# failed; otherwise the exit code a program left, or 1 (found in review). Which program left it is
# not known when a cmdlet failed last after a program had failed earlier.
_LAUNCHER = "\n".join([
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
    "$OutputEncoding = [Text.Encoding]::UTF8",
    "$global:LASTEXITCODE = 0",
    "$global:HalcyonOk = $true",
    "$halcyonText = $env:HALCYON_COMMAND",
    "$halcyonErrors = $null",
    "[void][Management.Automation.Language.Parser]::ParseInput($halcyonText, [ref]$null, [ref]$halcyonErrors)",
    "if ($halcyonErrors) { foreach ($e in $halcyonErrors) { [Console]::Out.WriteLine($e.Message) }; exit 1 }",
    "$halcyonTracked = $halcyonText + \"`n\" + '$global:HalcyonOk = $?'",
    "[void][Management.Automation.Language.Parser]::ParseInput($halcyonTracked, [ref]$null, [ref]$halcyonErrors)",
    "if ($halcyonErrors) { $halcyonTracked = $halcyonText }",
    "& ([ScriptBlock]::Create($halcyonTracked))",
    "if ($global:HalcyonOk) { exit 0 }",
    "if ($global:LASTEXITCODE) { exit $global:LASTEXITCODE }",
    "exit 1",
])
_COMMAND_VARIABLE = "HALCYON_COMMAND"


def argv(command: str) -> list[str]:
    """How the command is started (on Windows the command itself goes in `environment`)."""
    if WINDOWS:
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _LAUNCHER]
    return ["/bin/sh", "-c", command]


def environment(command: str) -> dict[str, str]:
    env = dict(os.environ)
    if WINDOWS:
        env[_COMMAND_VARIABLE] = command
    return env


class _Job:
    """
    A Windows job object: every process the command starts belongs to it, background ones too, and
    ending the job ends them all. Windows ends it as well when its last handle closes, so if
    Halcyon dies, the command's processes die with it.

    The shell is added just after it starts. PowerShell takes far longer than that to load before
    it runs anything, so nothing the command starts can be outside the job.
    """

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel = kernel

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Counters),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObject failed")
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.close()
            raise OSError(error, "SetInformationJobObject failed")

    def add(self, process: subprocess.Popen) -> bool:
        handle = getattr(process, "_handle", None)
        return bool(handle is not None and self._kernel.AssignProcessToJobObject(self.handle, int(handle)))

    def end(self) -> None:
        if self.handle:
            self._kernel.TerminateJobObject(self.handle, 1)

    def close(self) -> None:
        if self.handle:
            self._kernel.CloseHandle(self.handle)
            self.handle = None


def _end_tree(process: subprocess.Popen, job: _Job | None) -> None:
    """End the command and everything it started, whether or not the shell has already ended."""
    if job is not None:
        try:
            job.end()
        except OSError:
            pass
    elif WINDOWS:
        if process.poll() is None:
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass
    else:
        try:
            # The command's own process group: it outlives the shell while anything in it runs.
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass


class _Output:
    """What the command prints: the first `_KEPT_BYTES` kept, the rest only counted."""

    def __init__(self) -> None:
        self.kept = bytearray()
        self.dropped = 0

    def feed(self, chunk: bytes) -> None:
        room = max(0, _KEPT_BYTES - len(self.kept))
        self.kept += chunk[:room]
        self.dropped += max(0, len(chunk) - room)

    def text(self) -> str:
        output = _decode(bytes(self.kept), cut=self.dropped > 0).replace("\r\n", "\n").strip()
        extra = max(0, len(output) - OUTPUT_CHARS)
        if extra or self.dropped:
            output = output[:OUTPUT_CHARS]
            note = (f"{extra} more characters" if not self.dropped
                    else f"about {extra + self.dropped} more characters")
            output += f"\n... ({note} not shown)"
        return output


def _decode(data: bytes, cut: bool = False) -> str:
    """
    UTF-8, which PowerShell and most programs write here. Some Windows programs write the console's
    old code page into a pipe whatever PowerShell asks; then that is used. A mix of the two cannot
    be read back exactly, and is not promised.
    """
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        if cut and exc.start >= len(data) - 3:
            try:
                return data[:exc.start].decode("utf-8")     # a letter split by the cut
            except UnicodeDecodeError:
                pass
    if WINDOWS:
        try:
            import ctypes

            return data.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}")
        except (LookupError, UnicodeDecodeError, OSError, AttributeError):
            pass
    return data.decode("utf-8", errors="replace")


# The commands running now, so the stop button and closing the window can end them.
_lock = threading.Lock()
_running: dict[int, dict] = {}


def running() -> bool:
    """Is a command running?"""
    with _lock:
        return bool(_running)


def stop_running(reason: str = "stopped by the user") -> bool:
    """End every running command (the stop button). False when none was running."""
    with _lock:
        entries = list(_running.values())
        for entry in entries:
            entry["stop"] = entry["stop"] or reason
    return bool(entries)


def stop_all(wait: float = 10.0) -> None:
    """Closing the window: end every running command and wait until each has ended its processes."""
    stop_running("stopped because Halcyon was closed")
    deadline = time.monotonic() + wait
    while running() and time.monotonic() < deadline:
        time.sleep(0.05)


def run(command: str, folder: Path | str, *, time_limit: float = TIME_LIMIT,
        cancelled: Callable[[], bool] | None = None, start: Callable[..., subprocess.Popen] = subprocess.Popen) -> str:
    """Run an allowed command and say what happened, for the model to read."""
    if cancelled is not None and cancelled():
        # Stopped between the yes and the start: it never starts (found in review).
        return "❌ The command was stopped by the user before it started."
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    job = None
    if WINDOWS:
        try:
            job = _Job()
        except (OSError, AttributeError):
            job = None                   # taskkill /T is the fallback
    try:
        process = start(argv(command), cwd=str(folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, env=environment(command), **options)
    except OSError as exc:
        if job is not None:
            job.close()
        return f"❌ The command could not start: {exc}"
    if job is not None and not job.add(process):
        job.close()
        job = None
    entry = {"stop": ""}
    with _lock:
        _running[id(entry)] = entry
    output = _Output()

    def read() -> None:
        for chunk in iter(lambda: process.stdout.read(4096), b""):
            output.feed(chunk)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline, ended = time.monotonic() + time_limit, ""
    try:
        while process.poll() is None:
            if entry["stop"]:
                ended = entry["stop"]
                break
            if cancelled is not None and cancelled():
                ended = "stopped by the user"
                break
            if time.monotonic() >= deadline:
                ended = f"stopped after the {time_limit:g} s time limit"
                break
            time.sleep(0.05)
    finally:
        # Always, also when it ended by itself: what it left in the background ends with it, and
        # nothing keeps the output open.
        _end_tree(process, job)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        reader.join(timeout=5)
        if job is not None:
            job.close()
        with _lock:
            _running.pop(id(entry), None)
    text = output.text()
    if ended:
        return f"❌ The command was {ended}." + (f" Output so far:\n{text}" if text else "")
    code = process.returncode
    head = "✓ The command finished" if code == 0 else f"❌ The command failed with exit code {code}"
    return f"{head}." + (f" Output:\n{text}" if text else " It printed nothing.")
