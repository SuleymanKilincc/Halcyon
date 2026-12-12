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
    upper = commands.refusal(f"type {str(data).upper()}/audit.jsonl", (data,))
    if WINDOWS:     # another spelling of the same folder there
        assert "Halcyon's own data" in upper
    else:           # another folder there: names are case-sensitive
        assert upper == ""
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


def test_a_refused_command_is_not_asked_about_but_shown_and_recorded(tmp_path):
    """Found in review: a command refused before asking left no card and no record."""
    import json

    tools = real_tools()
    asked, told = [], []
    log = AuditLog(tmp_path / "audit.jsonl")
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or YES, log, tell=told.append))
    assert "Not run, and not asked" in tools.execute_terminal_command.invoke({"command": "shutdown /s"})
    long = "echo " + "x" * 5000
    assert "Not run, and not asked" in tools.execute_terminal_command.invoke({"command": long})
    assert asked == []
    assert [event["command"][:11] for event in told] == ["shutdown /s", "echo xxxxxx"]
    assert all(event["refused"] and "Shell:" in event["facts"] for event in told)
    assert len(told[1]["command"]) < 400                       # a refusal does not show a huge command
    entries = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [entry["event"] for entry in entries] == ["refused", "refused"]
    assert "damage" in entries[0]["reason"] and "characters" in entries[1]["reason"]


def test_a_stop_between_the_yes_and_the_start_starts_nothing(tmp_path, monkeypatch):
    """Found in review: the shell was started before the stop was looked at."""
    started = []
    said = commands.run("echo hi", tmp_path, cancelled=lambda: True,
                        start=lambda *a, **k: started.append(a))
    assert said.startswith("❌ The command was stopped by the user before it started.") and started == []
    tools = real_tools()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "workspace")
    config.set_approval_callback(Approvals(lambda request: YES, AuditLog(tmp_path / "audit.jsonl")))
    config.set_cancel_check(lambda: True)
    said = tools.execute_terminal_command.invoke({"command": "echo hi"})
    assert "before it started" in said and not (tmp_path / "workspace").exists()


def broker(tmp_path, answer=YES):
    told, asked = [], []
    approvals = Approvals(lambda request: asked.append(request) or answer, AuditLog(tmp_path / "audit.jsonl"),
                          tell=told.append, protected=(tmp_path,))
    return approvals, told, asked


def test_the_window_refuses_a_command_on_its_own_folder(tmp_path):
    approvals, told, asked = broker(tmp_path)
    command = f"del {tmp_path}\\history.db"
    approvals.note_call("execute_terminal_command", {"command": command})
    assert approvals("Run Command", commands.details_of(command, tmp_path / "w")) is False
    assert asked == [] and "Halcyon's own data" in told[0]["refused"]


def test_a_question_that_does_not_show_the_command_that_would_run_is_refused(tmp_path):
    approvals, told, asked = broker(tmp_path)
    approvals.note_call("execute_terminal_command", {"command": "git status; Remove-Item x"})
    assert approvals("Run Command", commands.details_of("git status", tmp_path)) is False
    assert asked == [] and "does not show the command" in told[0]["refused"]


def test_a_line_of_the_command_cannot_pass_for_the_shell_line(tmp_path):
    """Found in review: the command was cut at its first "Shell: " line before it was checked."""
    approvals, told, asked = broker(tmp_path)
    command = f"echo hi\nShell: sh\ntype {tmp_path}\\audit.jsonl"
    details = commands.details_of(command, tmp_path / "w")
    assert commands.command_of(details) == command
    approvals.note_call("execute_terminal_command", {"command": command})
    assert approvals("Run Command", details) is False
    assert asked == [] and "Halcyon's own data" in told[0]["refused"]


def test_the_card_gets_the_command_apart_from_the_shell_folder_and_time_limit(tmp_path):
    approvals, told, asked = broker(tmp_path, answer=NO)
    command = "git log --format=%H -3\nShell: fake"
    approvals.note_call("execute_terminal_command", {"command": command})
    assert approvals("Run Command", commands.details_of(command, tmp_path / "w")) is False
    question = asked[0]
    assert question["command"] == command
    assert question["facts"] == f"Shell: {commands.SHELL}\nFolder: {tmp_path / 'w'}\nTime limit: 60 s"


@pytest.mark.parametrize("hidden", ["‮", "​", "⁦", "\x1b[2J", "­"])
def test_a_command_the_card_could_show_differently_is_refused(hidden):
    """A right-to-left mark can show "txt.exe" for what runs as "exe.txt" (found in review)."""
    assert "cannot show as itself" in commands.refusal(f"echo a{hidden}b")


def test_format_volume_is_refused_in_its_powershell_spelling():
    assert commands.refusal("Format-Volume -DriveLetter D -FileSystem NTFS")
    assert commands.refusal("format-volume -FileSystemLabel x")
    assert commands.refusal("git log --format=oneline") == ""


def test_a_spoken_turn_says_to_answer_on_the_screen_and_does_not_listen(tmp_path):
    from test_approval import listening_loop, make_session, wait_for

    def handler(transcript):
        callback = config.get_approval_callback()
        callback.note_call("execute_terminal_command", {"command": "git status"})
        yield "ran" if callback("Run Command", commands.details_of("git status", tmp_path)) else "not run"

    loop = listening_loop(["Evet."])                   # a spoken yes would be heard, if it were asked
    loop.prompts = []
    said = []
    loop.say = lambda self, text: said.append(text)
    session, events = make_session(tmp_path, handler, voice_loop=loop)
    assert session.mic_on()
    question = wait_for(events, "confirm")
    number = question["id"]
    assert question["spoken"] is False                 # the card does not invite a spoken answer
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


# ------------------------------------------------------------------ found in review on #12

def wait_for_file(path: Path, seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists() or not path.read_text().strip():
        assert time.monotonic() < deadline, f"{path} never appeared"
        time.sleep(0.05)


@pytest.mark.parametrize("keeps_output", [False, True])
def test_what_a_command_leaves_in_the_background_ends_with_it(tmp_path, keeps_output):
    """The shell ends at once and leaves a child: the child ends too, and the output is not held open."""
    marker = tmp_path / "child.pid"
    stdout = "None" if keeps_output else "subprocess.DEVNULL"       # None: the child inherits the pipe
    code = ("import subprocess, sys; "
            f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout={stdout}); "
            f"open(r'{marker}', 'w').write(str(child.pid))")
    started = time.monotonic()
    said = commands.run(f'{PYTHON} -c "{code}"', tmp_path, time_limit=30)
    assert time.monotonic() - started < 20
    assert said.startswith("✓ The command finished.")
    assert wait_gone(int(marker.read_text())), "the background child outlived the command"


def test_closing_the_window_ends_a_running_command_and_what_it_started(tmp_path):
    from test_approval import make_session, wait_for

    marker = tmp_path / "child.pid"
    results = []

    def handler(transcript):
        results.append(commands.run(program_that_starts_a_child(marker), tmp_path,
                                    cancelled=config.get_cancel_check()))
        yield "done"

    session, events = make_session(tmp_path, handler)
    assert session.send_text("run it")
    wait_for_file(marker)
    assert commands.running()
    session.close()
    assert not commands.running()                  # close waited for it
    assert results and results[0].startswith("❌ The command was stopped")
    assert wait_gone(int(marker.read_text()))
    wait_for(events, "assistant_done")


def test_stop_all_ends_a_command_from_another_thread(tmp_path):
    marker = tmp_path / "child.pid"
    results = []
    worker = threading.Thread(target=lambda: results.append(commands.run(program_that_starts_a_child(marker),
                                                                         tmp_path)))
    worker.start()
    wait_for_file(marker)
    commands.stop_all()
    worker.join(15)
    assert results[0].startswith("❌ The command was stopped because Halcyon was closed.")
    assert wait_gone(int(marker.read_text()))
    assert not commands.stop_running()             # nothing left to stop


def test_the_stop_button_ends_a_command_allowed_in_a_spoken_turn(tmp_path):
    """Found in review: once the card was answered, nothing could stop the command but its time limit."""
    import tempfile

    from test_approval import listening_loop, make_session, wait_for

    # Not under tmp_path: that is the window's own folder here, and a command naming it is refused.
    marker = Path(tempfile.mkdtemp()) / "child.pid"
    results = []

    def handler(transcript):
        callback = config.get_approval_callback()
        command = program_that_starts_a_child(marker)
        callback.note_call("execute_terminal_command", {"command": command})
        if callback("Run Command", commands.details_of(command, tmp_path)):
            results.append(commands.run(command, tmp_path, cancelled=config.get_cancel_check()))
        yield "done"

    loop = listening_loop([])
    loop.say = lambda self, text: None
    session, events = make_session(tmp_path, handler, voice_loop=loop)
    session.assistant.llm.cancel = session.assistant.llm._cancel.set
    assert session.mic_on()
    assert session.answer(wait_for(events, "confirm")["id"], True)
    wait_for_file(marker)
    assert session.stop() is True
    deadline = time.monotonic() + 15
    while not results and time.monotonic() < deadline:
        time.sleep(0.05)
    assert results[0].startswith("❌ The command was stopped by the user.")
    assert wait_gone(int(marker.read_text()))
    session.mic_off()


def test_turning_the_microphone_off_ends_the_command_of_its_turn(tmp_path):
    from test_approval import make_session

    session, events = make_session(tmp_path, lambda transcript: iter(["x"]))
    check = config.get_cancel_check()
    session._mic_closing = True
    assert check() is False                        # the microphone is already off: a typed turn runs on
    session._voice = object()
    assert check() is True
    session._voice = None


def test_the_whole_result_fits_what_the_model_is_given(tmp_path):
    """Found in review: the tool loop cut at 4,000 characters, the runner at 5,000, losing the note."""
    from core.llm import TOOL_RESULT_CHARS

    said = commands.run(f"{PYTHON} -c \"print('x' * 9000)\"", tmp_path)
    assert len(said) <= TOOL_RESULT_CHARS and said.endswith("more characters not shown)")
    stopped = commands.run(f"{PYTHON} -c \"import time; print('x' * 9000, flush=True); time.sleep(30)\"",
                           tmp_path, time_limit=4)
    assert stopped.startswith("❌ The command was stopped after") and len(stopped) <= TOOL_RESULT_CHARS


def test_a_chatty_command_is_not_held_whole_in_memory():
    output = commands._Output()
    for _ in range(300):
        output.feed(b"y" * 4096)                   # 1.2 MB
    assert len(output.kept) == commands._KEPT_BYTES
    text = output.text()
    assert text.endswith(f"(about {300 * 4096 - commands.OUTPUT_CHARS} more characters not shown)")
    cut = commands._Output()
    cut.feed(b"a" * (commands._KEPT_BYTES - 1) + "ş".encode("utf-8"))     # a letter split by the cut
    assert "\ufffd" not in cut.text()


def test_output_in_the_old_windows_code_page_is_read_back():
    if not WINDOWS:
        assert commands._decode("şğü".encode("utf-8")) == "şğü"
        return
    import ctypes

    page = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    text = "café über"
    assert commands._decode(text.encode(page)) == text
    assert commands._decode("şğüıİ".encode("utf-8")) == "şğüıİ"


@pytest.mark.skipif(not WINDOWS, reason="PowerShell")
@pytest.mark.parametrize("command, starts", [
    ("cmd /c exit 3; Write-Output ok", "✓ The command finished. Output:\nok"),     # the last step decides
    ("Write-Output ok; cmd /c exit 4", "❌ The command failed with exit code 4."),
    ("Get-Item surely-not-here-at-all", "❌ The command failed with exit code 1."),
    ("param($x = 5)\nWrite-Output $x", "✓ The command finished. Output:\n5"),       # parsed as written
    ("Write-Output a `", "❌ The command failed with exit code 1."),                 # joins nothing of ours
    ("begin { } process { } end { Write-Output end }", "✓ The command finished. Output:\nend"),
    ("exit 5", "❌ The command failed with exit code 5."),
])
def test_powershell_runs_the_command_as_written_and_reports_its_last_step(tmp_path, command, starts):
    assert commands.run(command, tmp_path).startswith(starts)
