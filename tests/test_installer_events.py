"""
Tests for setup as the window of HalcyonSetup.exe runs it (installer/events.py): what it is told, and
that the steps are the console's own. Programs and Ollama are small local fakes; nothing is downloaded.
"""

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from installer import events
from installer.events import EventInstaller, send_plan
from installer.machine import pulled_on_disk
from installer.main import StepFailed
from installer.plan import Gpu, Machine, make_plan

ROOT = Path(__file__).resolve().parent.parent
LAPTOP = Machine(Gpu("RTX 4060", 8.0, 7.1, (560, 1)), ollama=True, winget=True, free_disk_gb=200)


def make(tmp_path, **kwargs):
    told = []
    installer = EventInstaller(tmp_path, make_plan(LAPTOP), "en", log=tmp_path / "install.log",
                               emit=lambda kind, **values: told.append((kind, values)), **kwargs)
    return installer, told


def script(body):
    return [sys.executable, "-c", body]


def test_pips_progress_and_its_lines_are_told_and_logged(tmp_path):
    installer, told = make(tmp_path)
    body = ("import os, sys; print('Downloading torch.whl (2.6 GB)'); print('Progress 10 of 40'); "
            "print('Progress 40 of 40'); print('\\x1b[32mdone\\x1b[0m ş'); print(os.environ.get('PIP_PROGRESS_BAR')); sys.exit(3)")
    assert installer.call([*script(body), "pip", "install", "x"]) == 3
    assert ("progress", {"done": 10, "total": 40}) in told and ("progress", {"done": 40, "total": 40}) in told
    lines = [values["text"] for kind, values in told if kind == "line"]
    assert lines == ["Downloading torch.whl (2.6 GB)", "done ş", "raw"]
    log = (tmp_path / "install.log").read_text(encoding="utf-8")
    assert "| done ş" in log and "exit 3" in log and "Progress" not in log.split("\n", 1)[1]


def test_the_pip_that_is_being_upgraded_is_not_given_an_option_it_may_not_know(tmp_path, monkeypatch):
    monkeypatch.delenv("PIP_PROGRESS_BAR", raising=False)
    installer, told = make(tmp_path)
    installer.call([*script("import os; print(os.environ.get('PIP_PROGRESS_BAR'))"), "pip", "--upgrade", "pip"])
    assert ("line", {"text": "None"}) in told


def test_spinners_and_bars_drawn_over_one_line_are_not_lines(tmp_path):
    installer, told = make(tmp_path)
    installer.call(script("import sys; sys.stdout.reconfigure(encoding='utf-8'); sys.stdout.write('-\\r|\\r██▒▒\\rFound Ollama\\r\\n')"))
    assert [v["text"] for k, v in told if k == "line"] == ["Found Ollama"]


def test_a_program_that_is_not_there_is_a_failed_step_not_a_crash(tmp_path):
    installer, _ = make(tmp_path)
    assert installer.call(["no-such-program-halcyon"]) == 127


@pytest.fixture
def ollama(monkeypatch):
    """An Ollama that answers /api/pull with `server.lines`."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.server.asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()
            for line in self.server.lines:
                self.wfile.write(json.dumps(line).encode() + b"\n")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(events, "OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


def test_the_model_is_pulled_with_its_size(tmp_path, ollama):
    ollama.lines = [{"status": "pulling manifest"},
                    {"status": "pulling a", "digest": "a", "total": 100},
                    {"status": "pulling a", "digest": "a", "total": 100, "completed": 60},
                    {"status": "pulling b", "digest": "b", "total": 50, "completed": 50},
                    {"status": "success"}]
    installer, told = make(tmp_path)
    installer.pull_model()
    assert ollama.asked["model"] == installer.plan.llm_model
    assert [tuple(v.values()) for k, v in told if k == "progress" and v["total"]] == [(0, 100), (60, 100), (110, 150)]


@pytest.mark.parametrize("lines", [[{"error": "no space left"}], [{"status": "pulling manifest"}], []])
def test_a_pull_that_did_not_succeed_fails_the_step(tmp_path, ollama, lines):
    ollama.lines = lines
    with pytest.raises(StepFailed):
        make(tmp_path)[0].pull_model()


def test_the_steps_are_told_in_order_and_a_failure_ends_them(tmp_path, monkeypatch):
    installer, told = make(tmp_path)

    def fail():
        raise StepFailed("x")
    monkeypatch.setattr(installer, "steps", lambda: [("a", "A", lambda: True, None), ("b", "B", lambda: False, lambda: None),
                                                     ("c", "C", lambda: False, fail), ("d", "D", lambda: False, fail)])
    assert installer.run() == 1
    assert told[0] == ("steps", {"titles": ["A", "B", "C", "D"]})
    assert [(v["n"], v["state"]) for k, v in told if k == "step"] == [
        (1, "run"), (1, "skip"), (2, "run"), (2, "done"), (3, "run"), (3, "failed")]


def test_it_never_opens_halcyon_or_waits_for_an_answer(tmp_path, monkeypatch):
    installer, _ = make(tmp_path)
    monkeypatch.setattr(installer, "steps", lambda: [])
    monkeypatch.setattr(installer, "start", lambda cmd: pytest.fail("opened"))
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("asked"))
    assert installer.run() == 0


def test_the_plan_is_one_ascii_line_and_an_update_does_not_count_the_packages(capsys):
    send_plan("tr", make_plan(LAPTOP), LAPTOP)
    out = capsys.readouterr().out
    plan = json.loads(out)
    assert out.isascii() and out.count("\n") == 1 and plan["ok"] and plan["downloads"][0][1] == "2.84 GB"
    again = Machine(LAPTOP.gpu, True, True, 200, packages=True)
    send_plan("en", make_plan(again), again)
    update = json.loads(capsys.readouterr().out)
    assert update["downloads"][0][1] == "if needed" and "About 8.8 GB" in update["total"]
    full = Machine(None, False, False, 1)
    send_plan("en", make_plan(full), full)
    stuck = json.loads(capsys.readouterr().out)
    assert not stuck["ok"] and len(stuck["notes"]) == 2


def test_models_are_found_while_ollama_is_closed(tmp_path):
    folder = tmp_path / "manifests" / "registry.ollama.ai" / "library" / "qwen3.5"
    folder.mkdir(parents=True)
    (folder / "9b").write_text("{}")
    assert pulled_on_disk({"OLLAMA_MODELS": str(tmp_path)}) == {"qwen3.5:9b"}
    assert pulled_on_disk({"OLLAMA_MODELS": str(tmp_path / "none")}) == frozenset()


def test_the_window_looks_for_the_pythons_install_bat_does():
    program = (ROOT / "packaging" / "Setup.cs").read_text(encoding="utf-8")
    batch = (ROOT / "install.bat").read_text(encoding="utf-8")
    assert re.findall(r'"py", "-(3\.\d+) "', program) == re.search(r"in \(([\d. ]+)\)", batch)[1].split()
    rule = "not (3, 10) <= sys.version_info[:2] <= (3, 12)"
    assert rule in program and rule in batch
