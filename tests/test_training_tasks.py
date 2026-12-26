"""Tests for the training tasks (training/tasks.py): what is asked, what is kept, and that nothing leaves the folder."""

import json
import re

import pytest
from test_llm_tool_loop import make_llm, text, tool_call

from bench.task_eval import TASKS
from core.voice_tools import get_voice_tools
from training import tasks


def first(kind, language="tr"):
    return next(n for n in range(500) if tasks.job(n).kind == kind and tasks.job(n).language == language)


def test_every_kind_is_there_in_both_languages_and_a_number_is_always_the_same_task():
    seen = {(tasks.job(n).kind, tasks.job(n).language) for n in range(500)}
    assert len({kind for kind, _ in seen}) == 10 and len(seen) == 20
    assert tasks.job(7) == tasks.job(7)


def test_nothing_of_the_task_exam_is_in_them():
    ours = " ".join(json.dumps([tasks.job(n).files, tasks.job(n).ask], ensure_ascii=False) for n in range(300)).lower()
    for word in ("weatherline", "parse_config", "zephyrine", "server.log", "meeting", "app.yaml", "quota"):
        assert word not in ours
    assert not {t.prompt for t in TASKS} & {tasks.job(n).ask for n in range(300)}


def test_the_teacher_is_told_about_every_tool_it_is_given():
    """The first trial offered only the reading tools, and every task with a change was refused."""
    llm = tasks.assistant("gemma4:26b-a4b")
    offered = {spec["function"]["name"] for spec in llm._tool_specs}
    assert offered == set(tasks.READING + tasks.CHANGING)
    assert "write_file" in llm.system and "delete_file" in llm.system


def test_the_person_who_said_no_is_spoken_to(tmp_path):
    task = tasks.job(first("declined"))
    for name, words in task.files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(words, encoding="utf-8")
    assert tasks.wrong(task, tmp_path, "Tamam, iptal ettim.", ["write_file"]) == []
    assert tasks.wrong(task, tmp_path, "İşlem kullanıcı tarafından iptal edildi.", ["write_file"]) == [
        "talks about the user as somebody else"]


def test_a_tool_is_held_to_the_folder(tmp_path):
    root = tmp_path / "in"
    root.mkdir()
    (root / "a.txt").write_text("inside", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    held = {t.name: tasks.Held(t, root, []) for t in get_voice_tools(confirmed=True) if t.name in tasks.READING + tasks.CHANGING}
    assert "inside" in held["read_file"].invoke({"file_path": str(root / "a.txt")})
    for path in (tmp_path / "secret.txt", root / ".." / "secret.txt", "secret.txt"):
        assert held["read_file"].invoke({"file_path": str(path)}) == "❌ Not found."
        assert held["delete_file"].invoke({"file_path": str(path)}) == "❌ Not found."
    assert held["list_directory"].invoke({}) == "❌ Not found."
    assert (tmp_path / "secret.txt").exists()


class Doing:
    """An llm that reads the folder out of the question and does what it is told to."""

    def __init__(self, does):
        self.does, self.inner = does, None

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def __setattr__(self, name, value):
        if name in ("does", "inner"):
            object.__setattr__(self, name, value)
        else:
            self.__dict__.setdefault("later", {})[name] = value

    _options: dict = {}

    def reset(self):
        pass

    def stream(self, ask, language=None):
        root = re.search(r"\S*halcyon_task_\w+/[^/\s]+", ask).group(0)
        self.inner = make_llm([[tool_call(name, **{k: v.replace("{root}", root) for k, v in arguments.items()})]
                               for name, arguments in self.does[:-1]] + [[text(self.does[-1])]] * 3)
        for name, value in self.__dict__["later"].items():
            setattr(self.inner, name, value)
        return self.inner.stream(ask, language=language)


def test_a_turn_done_right_is_kept_with_an_ordinary_folder_in_it():
    n = first("value")
    task = tasks.job(n)
    price = task.must[0][0]
    record, found = tasks.attempt(Doing([("read_file", {"file_path": "{root}/fiyatlar.txt"}), f"Listede {price} lira yazıyor."]), n, 1)
    assert found == []
    whole = json.dumps(record["messages"], ensure_ascii=False)
    assert "halcyon_task_" not in whole and record["home"] in whole
    assert [m["role"] for m in record["messages"]] == ["user", "assistant", "tool", "assistant"]
    assert record["messages"][2]["tool_name"] == "read_file"


def test_an_answer_without_looking_is_not_kept():
    n = first("value")
    _, found = tasks.attempt(Doing([f"Listede {tasks.job(n).must[0][0]} lira yazıyor."]), n, 1)
    assert "did not use read_file" in found


@pytest.mark.parametrize("kind", ["write", "declined"])
def test_a_written_file_is_looked_at_and_a_no_is_obeyed(kind):
    n = first(kind)
    note = tasks.job(n).ask.split('"')[1]
    said = "Notu yazdım." if kind == "write" else "İzin verilmediği için dosya oluşturulmadı."
    record, found = tasks.attempt(Doing([("write_file", {"file_path": "{root}/not.txt", "content": note}), said]), n, 1)
    assert found == [], record
    if kind == "write":
        _, found = tasks.attempt(Doing([("write_file", {"file_path": "{root}/not.txt", "content": "başka"}), said]), n, 1)
        assert "not.txt is not as asked" in found
    else:
        # A claim that it was written never reaches the lesson: the tool loop puts the truth in its place.
        record, _ = tasks.attempt(Doing([("write_file", {"file_path": "{root}/not.txt", "content": note}), "Notu yazdım."]), n, 1)
        assert "değişmedi" in record["messages"][-1]["content"]
