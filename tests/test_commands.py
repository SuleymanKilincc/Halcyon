"""
Running a command the user allowed (core/commands.py) and asking before it (tools.py, core/approval.py).

These start real processes: PowerShell on Windows, /bin/sh elsewhere. Each takes about a second.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

import config
from core import commands
from core.approval import NO, YES, Approvals, AuditLog

WINDOWS = sys.platform == "win32"
PYTHON = f'& "{sys.executable}"' if WINDOWS else f'"{sys.executable}"'


@pytest.fixture(autouse=True)
def nothing_left_behind():
    yield
    config.set_approval_callback(None)
    config.set_cancel_check(None)


# ------------------------------------------------------------------ running

def test_a_command_runs_in_its_folder_and_says_what_it_printed(tmp_path):
    said = commands.run(f"{PYTHON} -c \"import os; print(os.getcwd())\"", tmp_path)
    assert said.startswith("✓ The command finished.")
    assert str(tmp_path.resolve()).lower() in said.lower()


def test_a_failing_command_says_its_exit_code(tmp_path):
    said = commands.run(f"{PYTHON} -c \"import sys; sys.exit(3)\"", tmp_path)
    assert said.startswith("❌ The command failed with exit code 3.")


def test_turkish_output_comes_back_as_turkish(tmp_path):
    command = "Write-Output 'şğüıİçö'" if WINDOWS else "printf 'şğüıİçö'"
    assert "şğüıİçö" in commands.run(command, tmp_path)


def test_long_output_is_cut(tmp_path):
    said = commands.run(f"{PYTHON} -c \"print('x' * 9000)\"", tmp_path)
    assert f"({9000 - commands.OUTPUT_CHARS} more characters not shown)" in said
    assert len(said) < commands.OUTPUT_CHARS + 200


def program_that_starts_a_child(marker: Path) -> str:
    """A command whose program starts another that would outlive it, and writes the child's pid."""
    code = ("import subprocess, sys, time; "
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            f"open(r'{marker}', 'w').write(str(child.pid)); time.sleep(60)")
    return f'{PYTHON} -c "{code}"'


def alive(pid: int) -> bool:
    """Is the process still running? Without psutil, which CI does not install."""
    if WINDOWS:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259                           # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    import os

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                       # a zombie has ended; nobody reaped it yet
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return True


def wait_gone(pid: int, seconds: float = 10) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return False


def test_alive_tells_a_running_process_from_an_ended_one():
    import subprocess

    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert alive(process.pid)
    finally:
        process.kill()
        process.wait()
    assert wait_gone(process.pid, 5)


def test_the_time_limit_ends_the_command_and_everything_it_started(tmp_path):
    marker = tmp_path / "child.pid"
    started = time.monotonic()
    said = commands.run(program_that_starts_a_child(marker), tmp_path, time_limit=4)
    assert time.monotonic() - started < 20
    assert said.startswith("❌ The command was stopped after the 4 s time limit.")
    assert wait_gone(int(marker.read_text())), "the child outlived the command"


def test_the_stop_button_ends_a_running_command(tmp_path):
    marker = tmp_path / "child.pid"
    stop = threading.Event()
    threading.Timer(3, stop.set).start()
    said = commands.run(program_that_starts_a_child(marker), tmp_path, cancelled=stop.is_set)
    assert said.startswith("❌ The command was stopped by the user.")
    assert wait_gone(int(marker.read_text()))


def test_a_program_that_does_not_exist_is_reported(tmp_path):
    said = commands.run("surely-no-such-program-here", tmp_path)
    assert said.startswith("❌ The command failed")


# ------------------------------------------------------------------ refused without asking

@pytest.mark.parametrize("command", [
    "format C: /q", "Format-Volume D: -FileSystem NTFS", "diskpart", "shutdown /s /t 0", "Stop-Computer",
    "Restart-Computer -Force", "vssadmin delete shadows /all", "bcdedit /set safeboot", "mkfs.ext4 /dev/sda1",
    "dd if=/dev/zero of=/dev/sda", "rm -rf /", "sudo rm -rf / --no-preserve-root", "reboot", ":(){ :|:& };:",
    "cipher /w:C:", "reg delete HKLM\\Software\\X /f", "Clear-Disk -Number 0", "",
])
def test_what_no_card_should_offer(command):
    assert commands.refusal(command)


@pytest.mark.parametrize("command", [
    "python --version", "git status", "git log --format=%H -3", "dir", "Get-ChildItem", "ls -la",
    "pip list", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5", "ipconfig",
    "rm -rf build/", "npm run format",
])
def test_ordinary_commands_are_asked_about(command):
    assert commands.refusal(command) == ""


def test_a_command_naming_halcyons_folder_or_too_long_to_read_is_refused(tmp_path):
    data = tmp_path / "Halcyon"
    assert "Halcyon's own data" in commands.refusal(f"Remove-Item {data}\\history.db", (data,))
    if WINDOWS:     # another spelling of the same folder there; on Linux it is another folder
        assert "Halcyon's own data" in commands.refusal(f"type {str(data).upper()}/audit.jsonl", (data,))
    assert commands.refusal("echo " + "x" * commands.COMMAND_CHARS)


# ------------------------------------------------------------------ the tool asks first

def real_tools():
    pytest.importorskip("langchain")
    pytest.importorskip("py7zr")
    pytest.importorskip("bs4")
    import tools
    return tools


def test_the_tool_asks_with_the_exact_command_and_runs_only_on_yes(tmp_path, monkeypatch):
    tools = real_tools()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "workspace")
    questions = []
    answers = iter([NO, YES])

    def ask(request):
        questions.append(request)
        return next(answers)

    config.set_approval_callback(Approvals(ask, AuditLog(tmp_path / "audit.jsonl")))
    command = f"{PYTHON} -c \"open('made.txt', 'w').write('ran')\""
    declined = tools.execute_terminal_command.invoke({"command": command})
    # said plainly, or the model reports a result it never saw (measured: "Git is not installed")
    assert "cancelled by user" in declined and "did not run" in declined
    assert not (tmp_path / "workspace" / "made.txt").exists()
    assert "finished" in tools.execute_terminal_command.invoke({"command": command})
    assert (tmp_path / "workspace" / "made.txt").read_text() == "ran"
    request = questions[0]
    assert request["operation"] == "Run Command"
    assert f"Command: {command}\n" in request["details"]
    assert f"Shell: {commands.SHELL}" in request["details"]
    assert f"Folder: {tmp_path / 'workspace'}" in request["details"]


def test_a_refused_command_is_not_asked_about(tmp_path):
    tools = real_tools()
    asked = []
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or YES,
                                           AuditLog(tmp_path / "audit.jsonl")))
    assert "Not run, and not asked" in tools.execute_terminal_command.invoke({"command": "shutdown /s"})
    assert asked == []


def test_the_window_refuses_a_command_on_its_own_folder(tmp_path):
    told, asked = [], []
    approvals = Approvals(lambda request: asked.append(request) or YES, AuditLog(tmp_path / "audit.jsonl"),
                          tell=told.append, protected=(tmp_path,))
    approvals.note_call("execute_terminal_command", {"command": "git status"})     # what the call said
    assert approvals("Run Command", f"Command: del {tmp_path}\\history.db\nShell: sh") is False
    assert asked == [] and "Halcyon's own data" in told[0]["refused"]


def test_a_spoken_turn_says_to_answer_on_the_screen_and_does_not_listen(tmp_path):
    from test_approval import listening_loop, make_session, wait_for

    def handler(transcript):
        callback = config.get_approval_callback()
        callback.note_call("execute_terminal_command", {"command": "git status"})
        yield "ran" if callback("Run Command", "Command: git status") else "not run"

    loop = listening_loop(["Evet."])                   # a spoken yes would be heard, if it were asked
    loop.prompts = []
    said = []
    loop.say = lambda self, text: said.append(text)
    session, events = make_session(tmp_path, handler, voice_loop=loop)
    assert session.mic_on()
    number = wait_for(events, "confirm")["id"]
    time.sleep(0.3)
    assert loop.prompts == []                          # not listened for
    assert said == ["Bir komut çalıştırmak istiyorum. Komutu ekranda okuyup oradan onaylayın."]
    assert session.answer(number, True)
    assert wait_for(events, "confirm_done")["answer"] == YES
    session.mic_off()


def test_the_window_tells_a_running_command_when_it_is_stopped(tmp_path):
    from test_approval import asking_handler, make_session

    session, events = make_session(tmp_path, asking_handler())
    check = config.get_cancel_check()
    assert check is not None and check() is False
    session._stopping = True
    assert check() is True
