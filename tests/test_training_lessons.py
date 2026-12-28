"""Tests for the lessons (training/lessons.py): what the model learns is what Halcyon sends."""

import json

import pytest

from core.modes import GENERAL_SYSTEM_TYPED
from training import lessons

TALK = {"id": "3-0", "kind": "small talk", "language": "tr", "spoken": False, "form": "casual", "name": "", "lady": False,
        "turns": [{"role": "user", "text": "Dün kar yağdı."}, {"role": "assistant", "text": "Sokaklar sessizleşmiştir."},
                  {"role": "user", "text": "Evet, çok sessiz."}, {"role": "assistant", "text": "Karın en güzel yanı o."}]}
HOME = "C:/Users/deniz/Desktop/Ev"
TASK = {"id": "4-0", "kind": "value", "language": "tr", "spoken": False, "form": "plain", "name": "", "lady": False, "home": HOME,
        "messages": [
            {"role": "user", "content": f"{HOME}/fiyatlar.txt dosyasına göre çadır ne kadar?"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"file_path": f"{HOME}/fiyatlar.txt"}}}]},
            {"role": "tool", "tool_name": "read_file", "content": "1| çadır: 632 TL"},
            {"role": "assistant", "content": "Çadır 632 TL."}]}
# A short stand-in for the model's own template, with the same signs around an answer.
TEMPLATE = ("{%- for m in messages -%}{%- if m.role == 'assistant' -%}{%- generation -%}"
            "{{- '<|im_start|>assistant\\n<think></think>' ~ m.content -}}"
            "{%- for c in m.tool_calls or [] -%}{{- '<tool_call>' ~ c.function.name -}}{%- endfor -%}"
            "{{- '<|im_end|>' -}}{%- endgeneration -%}"
            "{%- else -%}{{- '<|im_start|>' ~ m.role ~ '\\n' ~ m.content ~ '<|im_end|>' -}}{%- endif -%}{%- endfor -%}")


@pytest.fixture(scope="module")
def assistants():
    return {}


def test_a_conversation_is_put_where_halcyon_puts_it(assistants):
    made, why = lessons.lesson(TALK, assistants)
    assert why == ""
    system, first = made["messages"][0]["content"], made["messages"][1]["content"]
    assert system.startswith(GENERAL_SYSTEM_TYPED[:80]) and "never 'siz'" in system
    assert first.startswith("(Now: ") and "Dün kar yağdı." in first
    assert [m["role"] for m in made["messages"]] == ["system", "user", "assistant", "user", "assistant"]
    assert {"read_file", "search_web", "write_file", "remember"} <= {t["function"]["name"] for t in made["tools"]}
    assert lessons.lesson(TALK, assistants)[0] == made            # the same example always gives the same lesson


def test_nothing_of_this_computer_is_in_a_lesson(assistants):
    from pathlib import Path

    whole = json.dumps([lessons.lesson(r, assistants)[0]["messages"] for r in (TALK, TASK)], ensure_ascii=False)
    assert Path.home().as_posix() not in whole and str(Path.home()).replace("\\", "\\\\") not in whole
    assert "{environment}" not in whole and "Environment: Windows." in whole


def test_a_lesson_made_on_linux_is_the_same(assistants, monkeypatch):
    import platform
    from types import SimpleNamespace

    from core import voice_tools

    here = lessons.lesson(TALK, assistants)[0]
    monkeypatch.setattr(voice_tools, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    there = lessons.lesson(TALK, {})[0]
    assert there == here and "PowerShell" in there["messages"][0]["content"]


def test_a_file_task_keeps_its_call_and_its_result(assistants):
    made, why = lessons.lesson(TASK, assistants)
    assert why == "" and "home folder is C:/Users/deniz." in made["messages"][0]["content"]
    assert [m["role"] for m in made["messages"][1:]] == ["user", "assistant", "tool", "assistant"]
    assert made["messages"][2]["tool_calls"][0]["function"]["name"] == "read_file"


def test_a_spoken_lesson_has_the_spoken_setup(assistants):
    typed = lessons.lesson(TALK, assistants)[0]["messages"][0]["content"]
    spoken = lessons.lesson({**TALK, "spoken": True}, assistants)[0]["messages"][0]["content"]
    assert typed != spoken


@pytest.mark.parametrize("answer", [
    "Otobüs saatleri hakkında güncel bilgiye sahip değilim.", "Sefer saatlerini belediyenin sitesinden kontrol edebilirsin.",
    "I don't have access to live scores.", "Check the airline's website for that."])
def test_not_knowing_what_could_be_looked_up_is_not_taught(assistants, answer):
    record = {**TALK, "turns": [TALK["turns"][0], {"role": "assistant", "text": answer}]}
    assert lessons.lesson(record, assistants) == (None, "says it cannot know what it could look up")


@pytest.mark.parametrize("answer", ["You can find more details on orbital mechanics in a physics textbook.",
                                    "Mekanizmanın detayları için bir biyoloji kitabına bakabilirsin.",
                                    "Bu dönemi tarih kitaplarından inceleyebilirsin."])
def test_an_answer_that_sends_the_user_to_a_book_is_left_out(assistants, answer):
    record = {**TALK, "turns": [TALK["turns"][0], {"role": "assistant", "text": answer}]}
    assert lessons.lesson(record, assistants) == (None, "sends the user to a book or a website")


def test_a_task_that_names_the_folder_of_the_test_is_left_out(assistants):
    call = {"function": {"name": "list_directory", "arguments": {"directory_path": "/tmp/halcyon_task__3z78h3a/"}}}
    record = {**TASK, "messages": [TASK["messages"][0], {"role": "assistant", "content": "", "tool_calls": [call]},
                                   {"role": "tool", "tool_name": "list_directory", "content": "Not found."}, *TASK["messages"][1:]]}
    assert lessons.lesson(record, assistants) == (None, "names the folder of the test")


def test_only_the_answers_are_learned(assistants):
    text = lessons.rendered(lessons.lesson(TASK, assistants)[0], TEMPLATE)
    pieces = lessons.parts(text)
    assert "".join(piece for piece, _ in pieces) == text
    assert [piece for piece, learned in pieces if learned] == ["<tool_call>read_file<|im_end|>", "Çadır 632 TL.<|im_end|>"]


def test_a_refused_example_is_no_lesson_and_what_is_left_out_is_counted():
    made, left_out = lessons.build([{**TALK, "turns": []}, TALK, {**TALK, "id": "5-0", "turns": [
        TALK["turns"][0], {"role": "assistant", "text": "Bilmiyorum."}]}])
    assert [one["id"] for one in made] == ["small talk-3-0"] and sum(left_out.values()) == 1


def test_a_book_as_a_present_is_no_book_to_look_things_up_in():
    assert not lessons.ELSEWHERE.search("Sevdiği bir filmin kitap uyarlamalarına bakmak iyi bir başlangıç olabilir.")


def test_what_a_reader_found_wrong_is_left_out(tmp_path):
    listed = tmp_path / "wrong.txt"
    listed.write_text("# read on 28 December\n\nsmall talk-3-0: says it: twice\n", encoding="utf-8")
    refused = lessons.refused_by_reader(listed)
    assert refused == {"small talk-3-0"}
    made, left_out = lessons.build([TALK, {**TALK, "id": "3-1"}], refused)
    assert [one["id"] for one in made] == ["small talk-3-1"] and left_out == {"a reader found it wrong": 1}


def test_a_wrong_id_in_the_list_is_an_error():
    with pytest.raises(ValueError, match="small talk-9-9"):
        lessons.build([TALK], {"small talk-9-9"})
