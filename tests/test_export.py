"""Tests for saving a chat as Markdown (ui/export.py) and the dialog that asks where (ui/app.py)."""

import pytest

from ui.app import Bridge
from ui.export import closed, file_name, to_markdown
from ui.history import History
from ui.session import Session

CHAT = {"title": "Balon turu", "created": 1_797_000_000.0}


def message(role, text, **more):
    return {"role": role, "text": text, "via": "text", "status": "", **more}


def test_a_chat_is_written_as_the_window_shows_it():
    made = to_markdown(CHAT, [message("user", "Ne zaman?", files=["C:\\Users\\Süleyman\\not`lar.txt"]),
                              message("assistant", "14 Mayıs, **05.30**.", status="stopped"),
                              message("user", "Peki nerede?", via="voice"),
                              message("assistant", "Göreme.", via="voice", status="interrupted")], "tr")
    assert made.startswith("# Balon turu\n\n*Halcyon ile bir sohbet, 2026-12-1")
    assert made.split("*\n\n", 1)[1] == (
        "## Sen\n\nNe zaman?\n\n- Ekli: `` not`lar.txt ``\n\n"
        "## Halcyon (durduruldu)\n\n14 Mayıs, **05.30**.\n\n"
        "## Sen (sesli)\n\nPeki nerede?\n\n"
        "## Halcyon (sesli, yarıda kesildi)\n\nGöreme.\n")
    assert "Süleyman" not in made           # the folder of an attached file says the user's name


def test_a_message_that_is_only_a_file_and_an_unknown_language_still_work():
    made = to_markdown(CHAT, [message("user", "", files=["/home/a/x.pdf"])], "de")
    assert made.endswith("## You\n\n- Attached: `x.pdf`\n")


@pytest.mark.parametrize(("text", "ending"), [
    ("Look:\n```python\nprint(1)", "\n```"),
    ("````md\n```\ninner\n```", "\n````"),                  # a shorter fence inside does not close it
    ("~~~\ncode\n```", "\n~~~"),
    ("```python\nx\n```\nDone.", ""),
    ("Use ```x``` here\n```inline```", ""),
    ("plain", ""),
])
def test_a_code_block_left_open_does_not_swallow_the_rest(text, ending):
    assert closed(text) == text + ending


@pytest.mark.parametrize(("title", "name"), [
    ("C:\\x/y: \"ne?\" <b>|*", "C x y ne b.md"), ("con", "_con.md"), ("LPT1.txt", "_LPT1.txt.md"),
    ("console", "console.md"), ("  ..  ", "Sohbet.md"), ("a\nb", "a b.md"), ("Uzun başlık…", "Uzun başlık.md"),
    ("ş" * 200, "ş" * 80 + ".md")])
def test_the_file_gets_a_name_windows_takes(title, name):
    assert file_name(title, "tr") == name


class FakeWindow:
    def __init__(self, picked):
        self.picked, self.asked = picked, None

    def create_file_dialog(self, kind, **options):
        self.asked = options
        return self.picked


def bridge_for(tmp_path, picked):
    history = History(tmp_path / "history.db")
    chat = history.create("Balon: turu?")
    history.add(chat, "user", "Ne zaman?")
    history.add(chat, "assistant", "Sabah ğşç")
    bridge, window = Bridge(language="tr"), FakeWindow(picked)
    bridge._attach(window, Session(lambda event: None, history=history))
    return bridge, window, chat, history


def test_the_chat_is_saved_where_the_dialog_says(tmp_path):
    pytest.importorskip("webview")
    target = tmp_path / "Işıl ğ.md"
    for picked in ((str(target),), str(target)):             # pywebview gives either, by platform
        bridge, window, chat, history = bridge_for(tmp_path, picked)
        assert bridge.export_chat(chat, "en") == {"result": "saved", "name": "Işıl ğ.md"}
        assert window.asked["save_filename"] == "Balon turu.md"
        text = target.read_text(encoding="utf-8")
        assert text.startswith("# Balon: turu?\n") and "## You\n\nNe zaman?\n\n## Halcyon\n\nSabah ğşç\n" in text
        history.close()


def test_a_dialog_closed_or_a_place_that_cannot_be_written_is_told_apart(tmp_path):
    pytest.importorskip("webview")
    for picked, result in ((None, "cancelled"), ((str(tmp_path / "none" / "x.md"),), "failed")):
        bridge, _, chat, history = bridge_for(tmp_path, picked)
        assert bridge.export_chat(chat) == {"result": result}
        assert bridge.export_chat(999) == {"result": "failed"}       # deleted meanwhile
        history.close()
    assert Bridge().export_chat(1) == {"result": "failed"}
