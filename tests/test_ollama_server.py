"""Tests for starting Ollama (core/ollama_server.py). The server and the clock are fakes: nothing is started."""

import os
import subprocess
import sys
import time

import pytest

from core.ollama_server import MISSING, SILENT, START_SECONDS, OllamaServer, StartProblem

LOCAL = "http://localhost:11434"


class FakeProcess:
    """Enough of Popen: `_handle` 0 is no real process, so the Windows job does not take it."""

    _handle = 0

    def __init__(self, ended=False):
        self.ended, self.terminated = ended, 0

    def poll(self):
        return 1 if self.ended else None

    def terminate(self):
        self.terminated += 1
        self.ended = True

    kill = terminate

    def wait(self, timeout=None):
        return 1


def make(url=LOCAL, *, up=(), find=lambda: "ollama.exe", process=None):
    """`up`: what each look at the server sees, the last one for ever after."""
    looks, started, now = list(up), [], [0.0]
    process = process or FakeProcess()

    def answers(base_url):
        return looks.pop(0) if len(looks) > 1 else looks[0]

    def popen(command, **options):
        started.append((command, options))
        return process

    def sleep(seconds):
        now[0] += seconds

    server = OllamaServer(url, find=find, answers=answers, popen=popen, sleep=sleep, clock=lambda: now[0])
    return server, started, process, now


def test_a_server_that_runs_is_used_and_left_running():
    server, started, process, _ = make(up=[True])
    server.ensure()
    server.close()
    assert started == [] and process.terminated == 0


def test_a_server_that_does_not_run_is_started_and_ends_with_halcyon():
    server, started, process, _ = make(up=[False, False, False, True])
    server.ensure()
    (command, options), = started
    assert command == ["ollama.exe", "serve"] and options["env"]["OLLAMA_HOST"] == "127.0.0.1:11434"
    assert options["stdout"] == subprocess.DEVNULL and process.terminated == 0
    server.close()
    server.close()
    assert process.terminated == 1


def test_without_ollama_the_reason_says_so():
    server, started, _, _ = make(up=[False], find=lambda: None)
    with pytest.raises(StartProblem) as problem:
        server.ensure()
    assert problem.value.reason == MISSING and started == []


def test_a_server_that_never_answers_is_ended_and_said():
    server, _, process, now = make(up=[False])
    with pytest.raises(StartProblem) as problem:
        server.ensure()
    assert problem.value.reason == SILENT and process.terminated == 1
    assert START_SECONDS <= now[0] < START_SECONDS + 1


def test_a_server_that_lost_the_address_to_another_is_not_waited_for():
    server, _, _, now = make(up=[False, False, True], process=FakeProcess(ended=True))
    server.ensure()                                     # the other one answers
    assert now[0] < 1
    server, _, _, now = make(up=[False], process=FakeProcess(ended=True))
    with pytest.raises(StartProblem):
        server.ensure()
    assert now[0] < 1


def test_a_server_on_another_computer_is_never_started_here():
    server, started, _, _ = make("http://192.168.1.20:11434", up=[False])
    with pytest.raises(StartProblem) as problem:
        server.ensure()
    assert problem.value.reason == SILENT and started == []


def test_a_command_that_cannot_run_is_a_reason_not_a_crash():
    def popen(command, **options):
        raise PermissionError("blocked")

    server = OllamaServer(LOCAL, find=lambda: "ollama.exe", answers=lambda url: False, popen=popen)
    with pytest.raises(StartProblem, match="blocked") as problem:
        server.ensure()
    assert problem.value.reason == SILENT


@pytest.mark.skipif(os.name != "nt", reason="Windows job objects")
def test_the_models_own_process_ends_with_the_server(tmp_path):
    """Ollama runs a model in a child process; left behind, it would keep the graphics memory."""
    note = tmp_path / "child"
    code = ("import subprocess, sys, time, pathlib\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"pathlib.Path({str(note)!r}).write_text(str(child.pid))\n"
            "time.sleep(60)")

    def popen(command, **options):
        return subprocess.Popen([sys.executable, "-c", code], **options)

    server = OllamaServer(LOCAL, find=lambda: "x", popen=popen,
                          answers=lambda url: note.exists() and note.read_text() != "")
    server.ensure()
    pid = note.read_text()
    running = lambda: pid in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],  # noqa: E731
                                            capture_output=True, text=True, errors="replace").stdout
    assert running()
    server.close()
    deadline = time.time() + 10
    while running() and time.time() < deadline:
        time.sleep(0.2)
    assert not running()
