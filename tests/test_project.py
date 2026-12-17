"""
Tests for projects: what may be saved and what the model is told (core/project.py), where the tools
work while one is open (config.py, tools.py), how they are kept (ui/history.py), and the session
that opens, changes and deletes them (ui/session.py). No window and no model.
"""

import sqlite3

import pytest

import config
from core.project import INSTRUCTION_CHARS, LONG, NAMES_SHOWN, NO_FOLDER, NO_NAME, ProjectProblem, check, statement
from test_history import exchange, make
from test_llm_tool_loop import make_llm, text
from test_ui_session import settle, slow_answer, wait_for
from ui.app import Bridge, choose_folder
from ui.history import History


@pytest.fixture
def store(tmp_path):
    history = History(tmp_path / "data" / "history.db")
    yield history
    history.close()


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "Robot kolu ğş"
    made.mkdir()
    (made / "notes.txt").write_text("Motor: six", encoding="utf-8")
    return made


@pytest.fixture
def tools():
    """The tools themselves, whose packages the test machines on GitHub do not have."""
    for package in ("langchain", "py7zr", "bs4"):
        pytest.importorskip(package)
    import tools

    return tools


@pytest.fixture(autouse=True)
def nothing_left_behind():
    yield
    config.set_project_folder(None)
    config.set_approval_callback(None)


# ------------------------------------------------------------ what may be saved

def test_a_project_is_cleaned_and_its_folder_may_be_left_out(folder):
    assert check("  Robot\n kol ", str(folder), " Be brief.\r\nUse\u200b Python. \n") == (
        "Robot kol", str(folder), "Be brief.\nUse Python.")
    assert check("Ideas", "", None) == ("Ideas", "", "")


@pytest.mark.parametrize(("name", "where", "instructions", "reason"), [
    (" \u200b ", "", "", NO_NAME),
    ("x", "relative/folder", "", NO_FOLDER),
    ("x", "C:/no/such/folder" if config.os.name == "nt" else "/no/such/folder", "", NO_FOLDER),
    ("x", "bad\0path", "", NO_FOLDER),
    ("x", "", "a" * (INSTRUCTION_CHARS + 1), LONG),
])
def test_what_cannot_be_saved(name, where, instructions, reason):
    with pytest.raises(ProjectProblem) as problem:
        check(name, where, instructions)
    assert problem.value.reason == reason


# --------------------------------------------------------- what the model is told

def project(folder="", instructions="", name="Robot"):
    return {"id": 1, "name": name, "folder": str(folder), "instructions": instructions}


def test_the_model_is_told_the_folder_the_names_in_it_and_the_instructions(folder):
    (folder / "src").mkdir()
    (folder / ".git").mkdir()
    said = statement(project(folder, "Be brief."))
    assert folder.as_posix() in said and "src/, notes.txt." in said and said.endswith("Be brief.")
    assert ".git" not in said and "Motor" not in said          # names only, never what a file says
    assert statement(None) == ""
    assert "folder" not in statement(project(instructions="Be brief."))


def test_many_names_are_cut_and_a_name_cannot_start_a_line(folder):
    for number in range(NAMES_SHOWN + 4):
        (folder / f"z{number:02}.txt").touch()
    said = statement(project(folder))
    assert "(and 5 more)" in said and len(said.splitlines()) == 2


def test_a_folder_that_is_gone_is_said(tmp_path):
    assert "is not there now" in statement(project(tmp_path / "gone"))


def test_the_project_reaches_the_prompt_of_the_next_message():
    llm = make_llm([[text("ok")], [text("ok")]])
    llm.project = lambda: statement(project(instructions="Say ahoy."))
    list(llm.stream("hi"))
    llm.project = lambda: ""
    list(llm.stream("hi"))
    first, second = (request["messages"][0]["content"] for request in llm._client.requests)
    assert "Say ahoy." in first and "Say ahoy." not in second


# ------------------------------------------------------------- where the tools work

def test_the_folder_the_tools_are_given(folder, tmp_path):
    assert config.workspace_dir() == config.WORKSPACE_DIR
    config.set_project_folder(folder)
    assert config.workspace_dir() == config.get_workspace_path() == folder
    assert config.get_workspace_path("a/b.txt") == (folder / "a" / "b.txt").resolve()
    config.set_project_folder(tmp_path / "gone")
    for ask in (config.workspace_dir, lambda: config.get_workspace_path("b.txt")):
        with pytest.raises(FileNotFoundError, match="is not there"):
            ask()


def test_relative_paths_mean_the_open_projects_folder(tools, folder, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "workspace")
    asked = []
    config.set_approval_callback(lambda operation, details: asked.append(details) or True)
    config.set_project_folder(folder)
    assert "Motor: six" in tools.read_file.invoke({"file_path": "notes.txt"})
    assert "notes.txt" in tools.list_directory.invoke({})
    tools.write_file.invoke({"file_path": "new.txt", "content": "x"})
    assert (folder / "new.txt").read_text() == "x" and str(folder / "new.txt") in asked[0]
    config.set_project_folder(None)
    tools.write_file.invoke({"file_path": "new.txt", "content": "y"})
    assert (tmp_path / "workspace" / "new.txt").read_text() == "y" and (folder / "new.txt").read_text() == "x"


def test_a_command_names_and_uses_the_projects_folder(tools, folder, monkeypatch):
    from core import commands

    ran = []
    monkeypatch.setattr(commands, "run", lambda command, where, cancelled=None: ran.append(where) or "ok")
    asked = []
    config.set_approval_callback(lambda operation, details: asked.append(details) or True)
    config.set_project_folder(folder)
    assert tools.execute_terminal_command.invoke({"command": "python --version"}) == "ok"
    assert ran == [folder] and str(folder) in asked[0]


def test_a_projects_folder_that_is_gone_is_never_made_again(tools, tmp_path):
    """Otherwise a drive taken out would come back as an empty folder with one new file in it."""
    gone = tmp_path / "gone"
    asked = []
    config.set_approval_callback(lambda *question: asked.append(question) or True)
    config.set_project_folder(gone)
    for result in (tools.write_file.invoke({"file_path": "a.txt", "content": "x"}),
                   tools.append_to_file.invoke({"file_path": "a.txt", "content": "x"}),
                   tools.execute_terminal_command.invoke({"command": "python --version"})):
        assert result.startswith("❌") and "is not there" in result
    assert not gone.exists() and asked == []
    (tmp_path / "other.txt").write_text("still readable")
    assert "still readable" in tools.read_file.invoke({"file_path": str(tmp_path / "other.txt")})


# -------------------------------------------------------------------- how it is kept

def test_projects_are_kept_by_name_and_deleting_one_keeps_its_chats(store):
    b = store.save_project(None, "Beta", "", "x")
    store.save_project(None, "alfa", "", "")
    chat = store.create("in it", b)
    store.create("in none")
    assert [p["name"] for p in store.projects()] == ["alfa", "Beta"]
    assert {c["title"]: c["project"] for c in store.chats()} == {"in it": b, "in none": None}
    assert store.search("in it")[0]["project"] == b and store.chat(chat)["project"] == b
    assert store.save_project(b, "Çizimler", "", "y") == b and store.project(b)["instructions"] == "y"
    assert store.delete_project(b) and not store.delete_project(b)
    assert store.save_project(b, "late", "", "") is None
    assert store.chat(chat)["project"] is None
    assert store.save_project(None, "new", "", "") > b          # a number is never used again


def test_a_file_from_before_projects_is_opened(tmp_path):
    path = tmp_path / "history.db"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE chats (id INTEGER PRIMARY KEY, title TEXT NOT NULL, pinned INTEGER NOT NULL DEFAULT 0,"
                      "created REAL NOT NULL, updated REAL NOT NULL); INSERT INTO chats VALUES (1, 'old', 0, 1, 1);")
    old.close()
    for _ in range(2):
        history = History(path)
        assert history.chats()[0]["project"] is None and history.projects() == []
        history.close()


# ----------------------------------------------------------------------- the session

def last(events, kind):
    return [event for event in events if event["type"] == kind][-1]


def test_a_new_project_is_opened_and_new_chats_go_into_it(store, folder):
    session, events, assistant = make(store)
    saved = session.save_project(None, "Robot", str(folder), "Be brief.")
    assert saved["ok"] and last(events, "projects")["current"] == saved["id"]
    assert config.workspace_dir() == folder and "Be brief." in assistant.llm.project()
    exchange(session, events)
    inside = session.chat_id
    assert store.chat(inside)["project"] == saved["id"]
    assert session.new_chat() and last(events, "conversation")["project"] == saved["id"]
    assert session.open_project(None)
    assert config.workspace_dir() == config.WORKSPACE_DIR and assistant.llm.project() == ""
    assert session.open_chat(inside)                       # its chat brings the project back
    assert last(events, "conversation")["project"] == saved["id"] and config.workspace_dir() == folder


def test_a_change_to_the_open_project_counts_at_once(store, folder):
    session, _, assistant = make(store)
    number = session.save_project(None, "Robot", "", "one")["id"]
    assert session.save_project(number, "Robot", str(folder), "two") == {"ok": True, "id": number}
    assert "two" in assistant.llm.project() and config.workspace_dir() == folder
    assert session.save_project(number, "", "", "")["reason"] == NO_NAME
    assert session.save_project(99, "x", "", "")["reason"] == "gone"


def test_deleting_the_open_project_leaves_the_chat_and_the_folder(store, folder):
    session, events, assistant = make(store)
    number = session.save_project(None, "Robot", str(folder), "Be brief.")["id"]
    exchange(session, events)
    chat = session.chat_id
    assert session.delete_project(number)
    assert session.chat_id == chat and store.chat(chat)["project"] is None
    assert last(events, "projects") == {"type": "projects", "projects": [], "current": None}
    assert assistant.llm.project() == "" and config.workspace_dir() == config.WORKSPACE_DIR
    assert (folder / "notes.txt").exists()


def test_the_project_stays_while_a_reply_is_written(store):
    session, events, _ = make(store, handler=slow_answer)
    number = session.save_project(None, "Robot", "", "")["id"]
    other = store.save_project(None, "Other", "", "")
    assert session.send_text("busy now")
    assert not session.open_project(None) and not session.delete_project(number)
    assert session.save_project(number, "Robot", "", "")["reason"] == "busy"
    assert session.save_project(None, "New", "", "")["reason"] == "busy"
    assert session.save_project(other, "Renamed", "", "")["ok"]      # one that is not open may change
    wait_for(events, "assistant_done")
    settle(session)
    assert not session.open_project(99)


def test_a_chat_is_moved_and_the_one_on_screen_takes_the_tools_along(store, folder):
    session, events, assistant = make(store)
    number = session.save_project(None, "Robot", str(folder), "Be brief.")["id"]
    session.open_project(None)
    exchange(session, events)
    here = session.chat_id
    other = store.create("other")
    assert session.move_chat(other, number) and session.project is None       # not the one on screen
    assert {c["id"]: c["project"] for c in last(events, "chats")["chats"]} == {here: None, other: number}
    assert session.move_chat(here, number) and session.chat_id == here
    assert config.workspace_dir() == folder and "Be brief." in assistant.llm.project()
    assert last(events, "projects")["current"] == number
    assert session.move_chat(here, None) and config.workspace_dir() == config.WORKSPACE_DIR
    assert not session.move_chat(here, 99) and not session.move_chat(99, number)
    assert store.chat(here)["project"] is None


def test_the_chat_being_answered_is_not_moved(store):
    session, events, _ = make(store, handler=slow_answer)
    number = store.save_project(None, "Robot", "", "")
    other = store.create("other")
    assert session.send_text("busy now")
    wait_for(events, "chat")
    assert not session.move_chat(session.chat_id, number) and session.move_chat(other, number)
    wait_for(events, "assistant_done")
    settle(session)


def test_without_saved_chats_there_are_no_projects():
    bridge = Bridge()
    assert bridge.open_project(1) is False and bridge.delete_project(1) is False and bridge.pick_folder() == ""
    assert bridge.save_project(None, "x", "", "") == {"ok": False, "reason": "failed"}


def test_a_folder_is_chosen_in_the_systems_dialog(tmp_path):
    pytest.importorskip("webview")

    class Window:
        def create_file_dialog(self, kind, directory=""):
            self.asked = directory
            return self.answer

    window = Window()
    window.answer = (str(tmp_path),)
    assert choose_folder(window, str(tmp_path)) == str(tmp_path) and window.asked == str(tmp_path)
    window.answer = None
    assert choose_folder(window, "C:/gone") == "" and window.asked == ""
