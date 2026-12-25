"""Tests for bench/cards.py: reading the exams' results and working out the card, with no model."""

import json

import pytest

import bench.cards as cards


@pytest.mark.parametrize("needed, card", [(5.10, 8), (5.9, 10), (8.3, 12), (13.5, 16), (14.0, 24), (21.0, 24),
                                          (22.0, 32), (40.0, None)])
def test_the_smallest_card_leaves_room_for_whisper_and_the_desktop(needed, card):
    assert cards.smallest_card(needed) == card


def test_the_results_the_exams_print_are_read():
    turkish = "m typed: 80/100 clean, 210 characters, 3.0 s an answer\n  x\nm spoken: 85/100 clean, 90 characters"
    assert cards.score("turkish", turkish) == [165, 200]
    assert cards.score("tasks", "=> m seed 7: 14/15 passed\n===== summary over 2 seeds: 28/30 task runs passed") == [28, 30]
    code = "  => 6/8 passed | median speed 41.5 tok/s | m 100% GPU"
    assert cards.score("code", code) == [6, 8] and cards.speed(code) == 41.5
    assert cards.score("code", "Traceback") is None


def test_the_real_exams_still_print_what_is_read_here():
    from bench.turkish_eval import report

    row = {"model": "m", "how": "typed", "group": "g", "answer": "a", "faults": [], "seconds": 1.0}
    assert cards.score("turkish", report([row, {**row, "how": "spoken", "faults": ["long"]}])) == [1, 2]


def test_a_figure_far_below_the_files_is_taken_from_the_card_instead(monkeypatch):
    import bench.vram as vram

    used = iter([1000, 19000, 1000, 19100, 1000, 9000])          # MiB before and after each load
    monkeypatch.setattr(cards, "_get", lambda _: {"models": [{"name": "moe:26b", "size": 17 * 2**30}]})
    monkeypatch.setattr(vram, "unload_all", lambda: None)
    monkeypatch.setattr(vram, "settle", lambda *_: next(used))
    monkeypatch.setattr(vram, "ollama_footprint", lambda *_: (1.09, 1.09))
    # The third load lands only partly on the card, so it gives no figure.
    assert cards.measure_memory("moe:26b") == {"8192": 16.93, "16384": 17.03}


def test_a_part_that_failed_is_run_again_and_a_finished_one_is_not(tmp_path, monkeypatch):
    ran, removed = [], []

    class Done:
        def __init__(self, stdout="", returncode=0):
            self.stdout, self.stderr, self.returncode = stdout, "", returncode

    def fake_run(arguments, **_):
        if arguments[0] == "nvidia-smi":
            return Done("L4")
        ran.append(arguments[2])
        if arguments[2] == "bench.task_eval" and ran.count("bench.task_eval") == 1:
            return Done("", 1)
        return Done({"bench.turkish_eval": "90/100 clean", "bench.task_eval": "summary: 28/30 task runs passed",
                     "bench.code_eval": "=> 6/8 passed | median speed 20.0 tok/s"}[arguments[2]])

    monkeypatch.setattr(cards.subprocess, "run", fake_run)
    monkeypatch.setattr(cards, "_get", lambda _: {"models": [{"name": "mine:9b"}]})
    monkeypatch.setattr(cards, "_ollama", lambda *a: removed.append(a[1]) if a[0] == "rm" else "")
    monkeypatch.setattr(cards, "without_vision", lambda model, _: model + "-text")
    monkeypatch.setattr(cards, "measure_memory", lambda _: {"8192": 5.1})

    first = cards.measure("mine:9b", tmp_path, keep=False)
    assert "tasks" not in first and first["code"] == [6, 8]
    second = cards.measure("mine:9b", tmp_path, keep=False)
    assert second["tasks"] == [28, 30]
    assert ran == ["bench.turkish_eval", "bench.turkish_eval", "bench.task_eval", "bench.code_eval", "bench.task_eval"]
    assert set(removed) == {"mine:9b-text"}          # the model that was there before stays
    cards.measure("mine:9b", tmp_path, keep=False)
    assert len(ran) == 5
    assert json.loads((tmp_path / "mine_9b.json").read_text())["speed"] == 20.0


def test_a_model_measured_before_the_english_exam_gets_only_that(tmp_path, monkeypatch):
    old = {"model": "a:9b", "memory": {"8192": 5.1}, "turkish": [1, 2], "tasks": [1, 2], "code": [1, 2], "speed": 1.0}
    (tmp_path / "a_9b.json").write_text(json.dumps(old))
    ran = []

    def fake_run(arguments, **_):
        ran.append(arguments[2:5])
        return type("Done", (), {"stdout": "40/50 clean\n41/50 clean", "stderr": "", "returncode": 0})

    monkeypatch.setattr(cards.subprocess, "run", fake_run)
    monkeypatch.setattr(cards, "_get", lambda _: {"models": []})
    monkeypatch.setattr(cards, "_ollama", lambda *_: "")
    monkeypatch.setattr(cards, "without_vision", lambda model, _: model)
    assert cards.measure("a:9b", tmp_path, keep=False) == {**old, "english": [81, 100]}
    assert ran == [["bench.turkish_eval", "--lang", "en"]]


def test_an_exam_with_nothing_right_is_taken_again(tmp_path, monkeypatch):
    (tmp_path / "a_9b.json").write_text(json.dumps(
        {"model": "a:9b", "memory": {"8192": 5.1}, "turkish": [1, 2], "english": [1, 2], "tasks": [0, 30], "code": [1, 2]}))
    done = type("Done", (), {"stdout": "summary: 28/30 task runs passed", "stderr": "", "returncode": 0})
    monkeypatch.setattr(cards.subprocess, "run", lambda *_, **__: done)
    monkeypatch.setattr(cards, "_get", lambda _: {"models": []})
    monkeypatch.setattr(cards, "_ollama", lambda *_: "")
    monkeypatch.setattr(cards, "without_vision", lambda model, _: model)
    result = cards.measure("a:9b", tmp_path, keep=False)
    # A model with every part on record is skipped without a look, so this one must not be.
    assert result["tasks"] == [28, 30]


def test_the_table_shows_what_is_missing_as_missing():
    table = cards.report([{"model": "a:9b", "memory": {"8192": 5.1}, "turkish": [165, 200]}])
    assert "| `a:9b` | 5.1 / - / - | 8 GB | 165/200 | - | - | - | - |" in table
