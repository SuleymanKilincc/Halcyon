"""
What the first live test of the window found (18 December 2026), each kept from coming back: the time
was unknown, a call during the follow-up time was taken for a request, a file dropped before a spoken
question was not given with it, and every file change asked again.
"""

import datetime
import threading

import config
from core.approval import ALWAYS, CHAT_ALLOWED, YES, Approvals, AuditLog
from core.llm import now_statement
from core.voice_tools import capability_statement
from test_approval import make_session, reply, wait_for
from test_ui_session import FakeVoiceLoop, make
from test_wake import loop, users  # noqa: F401 - the fixture
from voice.wake import HINT


def test_the_model_is_told_the_date_and_the_time():
    said = now_statement(datetime.datetime(2026, 12, 18, 9, 5, tzinfo=datetime.timezone(datetime.timedelta(hours=3))))
    assert "Friday, 18 December 2026, 09:05" in said and "UTC+0300" in said


def test_every_turn_carries_the_time():
    from test_llm_tool_loop import make_llm, text

    llm = make_llm([[text("Saat 11.")]])
    "".join(llm.stream("Saat kaç?"))
    sent = llm._client.requests[0]["messages"]
    assert "local time" not in sent[0]["content"]              # the system prompt stays the same all day
    assert sent[-1]["content"].startswith("(Now: ") and sent[-1]["content"].endswith("\nSaat kaç?")
    assert llm._history[0]["content"] == "Saat kaç?"            # and the saved question is as it was said


def test_reading_is_never_asked_about():
    class Tool:
        def __init__(self, name):
            self.name = name
    said = capability_statement([Tool("get_system_stats"), Tool("read_file")])
    assert "never need permission" in said and "kontrol edeyim mi" in said


def test_a_first_round_that_offers_to_look_at_a_named_place_is_not_shown():
    from langchain_core.tools import tool
    from test_llm_tool_loop import make_llm, text, tool_call

    @tool
    def list_directory(directory_path: str) -> str:
        """List a folder."""
        return "a.jpg"

    llm = make_llm([[text("İçeriklerini listeleyeyim mi?")], [tool_call("list_directory", directory_path="C:/w")],
                    [text("Bir resim var.")]], tools=[list_directory])
    assert "".join(llm.stream("C:/w klasöründe ne var?", language="tr")).strip() == "Bir resim var."


def test_saying_it_is_getting_the_system_stats_is_not_an_answer():
    from core.llm import deferral

    for said in ("Sistem istatistiklerini alıyorum.", "Sistem sıcaklıklarını kontrol ediyorum.",
                 "Sistemin donanım istatistiklerini alıyorum."):
        assert deferral(said) == "announce", said
    assert deferral("Ekran kartınız 63 derece, işlemci sıcaklığı alınamıyor.") is None


def test_a_call_while_awake_is_still_a_call(loop):  # noqa: F811
    loop.wake_word = True
    loop.hear("Hey Halcyon, saat kaç?")
    loop.hear("Hey Halcyon")                        # within the follow-up time
    assert users(loop) == ["saat kaç?"] and loop.said[-1] == "Efendim?"
    loop.hear("Hey Halcyon, yarın?")
    assert users(loop)[-1] == "yarın?"
    loop.hear("Merhaba nasılsın")                   # still awake: no call needed
    assert users(loop)[-1] == "Merhaba nasılsın" and HINT in loop.hints


def test_a_file_dropped_before_a_spoken_question_goes_with_it(tmp_path):
    turns = []

    def handler(transcript):
        turns.append(transcript.files)
        yield "Bir resim."

    loops = []
    session, events, _ = make(handler=handler, voice_loop=lambda h, e: loops.append(FakeVoiceLoop(h, e)) or loops[-1])
    picture = tmp_path / "a.jpg"
    picture.write_bytes(b"x")
    assert session.set_attached([str(picture)])
    assert session.mic_on()
    said = wait_for(events, "user")
    assert said["via"] == "voice" and said["files"] == [str(picture)]
    wait_for(events, "assistant_done")
    assert turns == [(str(picture),)]
    session.mic_off()


def changing_handler(path="C:/w/a.txt"):
    def handler(transcript):
        callback = config.get_approval_callback()
        for _ in range(2):
            yield "yazıldı. " if callback("Create File", f"Path: {path}") else "yazılmadı. "
        yield "silindi." if callback("Delete File", f"Path: {path}") else "silinmedi."
    return handler


def test_allowed_in_this_chat_covers_making_files_and_not_deleting(tmp_path):
    session, events = make_session(tmp_path, changing_handler())
    assert session.send_text("yaz")
    first = wait_for(events, "confirm")
    assert session.answer(first["id"], True, always=True)
    second = None
    for _ in range(300):
        cards = [e for e in events if e["type"] == "confirm"]
        if len(cards) == 3:
            break
        threading.Event().wait(0.01)
    second, third = cards[1], cards[2]
    assert second.get("allowed") is True and second["operation"] == "Create File"
    assert third["operation"] == "Delete File" and not third.get("allowed")      # still asked
    session.answer(third["id"], False)
    wait_for(events, "assistant_done")
    assert reply(events) == "yazıldı. yazıldı. silinmedi."
    answers = [e for e in session.audit.entries() if e["event"] == "answer"]
    assert [a["answer"] for a in answers] == [YES, YES, "no"] and answers[1]["via"] == "allowed for this chat"


def test_another_chat_asks_again(tmp_path):
    approvals = Approvals(lambda request: ALWAYS, AuditLog(tmp_path / "audit.jsonl"))
    assert approvals("Append to File", "Path: C:/w/a.txt") and approvals.allowed == {"Append to File"}
    approvals.forget_allowed()
    assert approvals.allowed == set()
    sensitive = Approvals(lambda request: ALWAYS, AuditLog(tmp_path / "b.jsonl"))
    assert sensitive("Write Sensitive File", "Path: C:/w/.env") and sensitive.allowed == set()
    assert set(CHAT_ALLOWED) == {"Create File", "Overwrite File", "Append to File"}
