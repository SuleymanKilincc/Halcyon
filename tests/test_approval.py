"""
Asking before a file is changed, and the record of it (core/approval.py, the window's questions).

Nothing here needs a model: the questions are asked by a handler that does what a file tool does
(calls the registered approval callback), and answered the way the page answers them.
"""

from __future__ import annotations

import threading
import time

import pytest

import config
from core.approval import CONFIRMED_TOOLS, NO, NO_ANSWER, STOPPED, YES, Approvals, AuditLog


@pytest.fixture(autouse=True)
def no_callback_left_behind():
    yield
    config.set_approval_callback(None)


def asked_by(answer):
    questions = []

    def ask(request):
        questions.append(request)
        return answer(request) if callable(answer) else answer
    return ask, questions


# ------------------------------------------------------------------ the broker

def test_a_yes_is_asked_recorded_and_the_result_follows(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    ask, questions = asked_by(YES)
    approvals = Approvals(ask, log)
    content = "x" * 2000
    approvals.note_call("write_file", {"file_path": "notes.txt", "content": content})
    assert approvals("Create File", "Path: C:/w/notes.txt\nSize: 2000 bytes") is True
    approvals.note_result("write_file", "✓ File written successfully: C:/w/notes.txt")

    (request,) = questions
    assert request["tool"] == "write_file" and request["operation"] == "Create File"
    assert request["preview"].startswith("x" * 600) and "(2000 characters)" in request["preview"]
    asked, answer, result = log.entries()
    assert [asked["event"], answer["event"], result["event"]] == ["asked", "answer", "result"]
    assert asked["id"] == answer["id"] == result["id"] == request["id"]
    assert asked["arguments"]["file_path"] == "notes.txt"
    assert len(asked["arguments"]["content"]) < 400           # the log keeps a short form of the content
    assert answer["answer"] == YES
    assert result["result"].startswith("✓ File written")


@pytest.mark.parametrize("ask, recorded", [
    (None, NO_ANSWER),                                     # no one to ask (the terminal voice loop)
    (lambda request: NO, NO),
    (lambda request: NO_ANSWER, NO_ANSWER),
    (lambda request: STOPPED, STOPPED),
    (lambda request: 1 / 0, "error"),                      # asking failed
    (lambda request: "sure", "error"),                     # anything but the four answers
])
def test_everything_but_a_clear_yes_is_a_no(tmp_path, ask, recorded):
    log = AuditLog(tmp_path / "audit.jsonl")
    approvals = Approvals(ask, log)
    approvals.note_call("delete_file", {"file_path": "a.txt"})
    assert approvals("Delete File", "Path: a.txt") is False
    assert log.entries()[-1] == {**log.entries()[-1], "event": "answer", "answer": recorded}
    approvals.note_result("delete_file", "❌ Operation cancelled by user")
    assert [e["event"] for e in log.entries()] == ["asked", "answer"]      # nothing was done


def test_an_action_that_cannot_be_recorded_is_not_taken(tmp_path):
    (tmp_path / "audit.jsonl").mkdir()                     # a folder where the log should be
    ask, questions = asked_by(YES)
    approvals = Approvals(ask, AuditLog(tmp_path / "audit.jsonl"))
    approvals.note_call("delete_file", {"file_path": "a.txt"})
    assert approvals("Delete File", "Path: a.txt") is False
    assert questions == []                                 # not even asked


def test_reads_leave_no_record(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    approvals = Approvals(asked_by(YES)[0], log)
    approvals.note_call("read_file", {"file_path": "a.txt"})
    approvals.note_result("read_file", "the text")
    assert log.entries() == []


def test_the_real_file_tools_ask_and_change_nothing_on_a_no(tmp_path):
    pytest.importorskip("langchain")
    pytest.importorskip("py7zr")
    pytest.importorskip("bs4")
    import tools

    answers = iter([NO, YES, NO, YES])
    approvals = Approvals(lambda request: next(answers), AuditLog(tmp_path / "audit.jsonl"))
    config.set_approval_callback(approvals)
    target = tmp_path / "note.txt"

    assert "cancelled" in tools.write_file.invoke({"file_path": str(target), "content": "hello"})
    assert not target.exists()
    assert "successfully" in tools.write_file.invoke({"file_path": str(target), "content": "hello"})
    assert target.read_text(encoding="utf-8") == "hello"
    assert "cancelled" in tools.delete_file.invoke({"file_path": str(target)})
    assert target.exists()
    assert "successfully" in tools.delete_file.invoke({"file_path": str(target)})
    assert not target.exists()


# ------------------------------------------------------------------ the tool set and the prompt

def test_the_confirmed_tools_are_the_ones_the_prompt_describes():
    from core.voice_tools import CONFIRMED, VOICE_GATED_TOOLS, capability_statement

    assert CONFIRMED == CONFIRMED_TOOLS
    assert set(CONFIRMED_TOOLS) <= set(VOICE_GATED_TOOLS)

    class Tool:
        def __init__(self, name):
            self.name = name

    plain = capability_statement([Tool("read_file")])
    asking = capability_statement([Tool("read_file"), *map(Tool, CONFIRMED_TOOLS)])
    assert "asks the user on the screen" not in plain
    assert "asks the user on the screen" in asking and "do not ask for permission in your reply" in asking
    cannot = asking.split("What you cannot do yet:")[1]
    assert "delete files" not in cannot and "run commands" in cannot


def test_the_tool_loop_hands_back_what_a_call_that_ran_returned():
    from test_llm_tool_loop import make_llm, shout, text, tool_call

    llm = make_llm([[tool_call("shout", word="hi")], [text("Done.")]], tools=[shout])
    done = []
    llm.on_tool_done = lambda name, result: done.append((name, result))
    assert "".join(llm.stream("shout hi")) == "Done."
    assert done == [("shout", "HI")]


# ------------------------------------------------------------------ the window

def asking_handler(operation="Delete File"):
    """What a reply does when the model calls a file tool: the tool asks, then the reply goes on."""
    def handler(transcript):
        callback = config.get_approval_callback()
        callback.note_call("delete_file", {"file_path": "C:/w/a.txt"})
        allowed = callback(operation, "Path: C:/w/a.txt")
        yield "deleted" if allowed else "kept"
    return handler


def make_session(tmp_path, handler, voice_loop=None, seconds=5.0):
    from test_ui_session import FakeController, FakeLLM

    from ui.session import Assistant, Session

    events = []
    llm = FakeLLM()
    llm._cancel = threading.Event()
    assistant = Assistant(llm=llm, handler=handler, controller=FakeController(), make_voice_loop=voice_loop,
                          describe={"model": "fake:1b", "hardware": "fake GPU"})
    session = Session(events.append, build=lambda: assistant, audit=AuditLog(tmp_path / "audit.jsonl"))
    session.answer_seconds = seconds
    session.start().join(2)
    return session, events


def wait_for(events, kind, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = [e for e in events if e["type"] == kind]
        if found:
            return found[-1]
        time.sleep(0.01)
    raise AssertionError(f"no {kind} event in {events}")


def reply(events):
    return "".join(e["text"] for e in events if e["type"] == "delta")


@pytest.mark.parametrize("yes, said", [(True, "deleted"), (False, "kept")])
def test_the_window_shows_the_question_and_the_reply_waits_for_the_answer(tmp_path, yes, said):
    session, events = make_session(tmp_path, asking_handler())
    assert session.send_text("delete a.txt")
    question = wait_for(events, "confirm")
    assert question["operation"] == "Delete File" and question["details"] == "Path: C:/w/a.txt"
    assert reply(events) == ""                              # nothing happens before the answer
    assert not session.answer(question["id"] + 1, True)     # an answer to another question is not this one's
    assert reply(events) == ""
    assert session.answer(question["id"], yes)
    wait_for(events, "assistant_done")
    assert reply(events) == said
    assert wait_for(events, "confirm_done") == {"type": "confirm_done", "id": question["id"],
                                                "answer": YES if yes else NO}
    assert not session.answer(question["id"], True)         # answered once; a second click changes nothing
    assert [e["event"] for e in session.audit.entries()] == ["asked", "answer"]


def test_no_answer_in_time_is_a_no(tmp_path):
    session, events = make_session(tmp_path, asking_handler(), seconds=0.2)
    session.send_text("delete a.txt")
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"
    assert wait_for(events, "confirm_done")["answer"] == NO_ANSWER


def test_the_stop_button_ends_the_question_with_a_no(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    session.send_text("delete a.txt")
    wait_for(events, "confirm")
    assert session.stop()
    wait_for(events, "assistant_done")
    assert wait_for(events, "confirm_done")["answer"] == STOPPED
    assert "deleted" not in reply(events)


def test_turning_the_microphone_off_ends_a_spoken_question(tmp_path):
    """The loop waits for its turn before letting go of the microphone, so waiting for it would hang."""
    from test_ui_session import FakeVoiceLoop

    session, events = make_session(tmp_path, asking_handler(), voice_loop=FakeVoiceLoop)
    assert session.mic_on()
    wait_for(events, "confirm")
    assert session.mic_off()
    assert wait_for(events, "confirm_done")["answer"] == STOPPED
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"


def test_a_session_without_an_audit_log_answers_nothing(tmp_path):
    from test_ui_session import make

    make()
    assert config.get_approval_callback() is None


# ------------------------------------------------------------------ the model

def file_tools():
    from langchain_core.tools import tool

    @tool
    def write_file(file_path: str, content: str) -> str:
        """Write a file."""
        return f"written {file_path}"

    @tool
    def delete_file(file_path: str) -> str:
        """Delete a file."""
        return "Operation cancelled by user"

    return [write_file, delete_file]


def test_what_counts_as_asking_for_a_change_and_as_claiming_one():
    from core.llm import asks_for_change, claims_change

    assert asks_for_change("C:/x klasörüne notlar.txt adında bir dosya oluştur")
    assert asks_for_change("old.txt dosyasını sil")
    assert asks_for_change("Delete the file old.txt")
    assert not asks_for_change("bana bir şiir yaz")                 # no file: a poem's "yazdım" is fine
    assert not asks_for_change("masaüstündeki dosyaları listele")   # a read
    for said in ("Dosyayı oluşturdum.", "Dosyayı sildim.", "The file has been created.", "I deleted old.txt."):
        assert claims_change(said), said
    for said in ("I have not changed any file.", "Dosya silinmedi.", "I will create the file."):
        assert not claims_change(said), said


def test_a_change_claimed_without_the_tool_is_sent_back_and_then_done():
    """Measured: "Dosyayı oluşturdum." with no tool call. The claim is never shown."""
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[text("Dosyayı oluşturdum.")],
                    [tool_call("write_file", file_path="C:/t/n.txt", content="x")],
                    [text("Dosyayı yazdım.")]], tools=file_tools())
    shown = "".join(llm.stream("C:/t klasörüne n.txt dosyası oluştur", language="tr"))
    assert shown == "Dosyayı yazdım."
    assert "Dosyayı oluşturdum" not in shown
    requests = llm._client.requests
    assert "no file tool has run" in requests[1]["messages"][0]["content"]
    # Thought through until a file tool has run, not after: thinking about the result used up
    # the reply's tokens (measured).
    assert [r.get("think") for r in requests] == [True, True, False]


def test_a_change_never_made_is_not_reported_as_made():
    from core.llm import NOT_CHANGED
    from test_llm_tool_loop import make_llm, text

    llm = make_llm([[text("Dosyayı oluşturdum.")], [text("Dosyayı oluşturuyorum.")]], tools=file_tools())
    shown = "".join(llm.stream("C:/t klasörüne n.txt dosyası oluştur", language="tr"))
    assert shown == NOT_CHANGED["tr"]
    assert llm._history[-1] == {"role": "assistant", "content": NOT_CHANGED["tr"]}


def test_a_question_back_is_not_taken_for_a_missing_change():
    from test_llm_tool_loop import make_llm, text

    llm = make_llm([[text("Hangi klasöre kaydedeyim?")]], tools=file_tools())
    assert "".join(llm.stream("notlar.txt dosyası oluştur", language="tr")) == "Hangi klasöre kaydedeyim?"
    assert len(llm._client.requests) == 1


def test_other_requests_are_streamed_and_not_thought_through():
    from test_llm_tool_loop import make_llm, text

    llm = make_llm([[text("Senin için bir şiir yazdım: ...")]], tools=file_tools())
    assert "".join(llm.stream("bana bir şiir yaz", language="tr")) == "Senin için bir şiir yazdım: ..."
    assert llm._client.requests[0].get("think") is False


# ------------------------------------------------------------------ answering out loud

@pytest.mark.parametrize("said, meant", [
    ("Evet.", YES), ("evet sil", YES), ("Tamam.", YES), ("Yes, delete it.", YES), ("Okay, go ahead.", YES),
    ("Hayır.", NO), ("İptal.", NO), ("Silme!", NO), ("No.", NO), ("Cancel that.", NO),
    # a word of refusal next to a yes is a no, never a yes
    ("Evet, yapma.", NO), ("Yes, no, wait.", NO), ("I don't know.", NO),
    # not an answer: asked again
    ("sil", None), ("hmm", None), ("Evet ama önce bana içeriği oku lütfen", None), ("What file?", None), ("", None),
])
def test_what_a_spoken_answer_means(said, meant):
    from core.approval import spoken_answer

    assert spoken_answer(said) == meant


def test_the_question_read_out_names_the_file_not_its_path():
    from core.approval import spoken_question

    request = {"operation": "Delete File", "details": "Path: C:\\w\\old.txt"}
    assert spoken_question(request, "tr") == "old.txt dosyasını sileyim mi? Evet ya da hayır deyin."
    request = {"operation": "Create File", "details": "Path: C:/w/n.txt\nSize: 3 bytes"}
    assert spoken_question(request, "en") == "Shall I create n.txt? Say yes or no."
    assert spoken_question({"operation": "Something new"}, "de") == "Shall I change this file? Say yes or no."


def heard(text):
    from voice.stt import Transcript

    return Transcript(text=text, language="tr", language_probability=1.0, duration_ms=0, latency_ms=0)


def listening_loop(answers, language="tr"):
    """A voice loop that hears `answers` in turn when asked; None waits for a click (or the end)."""
    from test_ui_session import FakeVoiceLoop

    class Listening(FakeVoiceLoop):
        prompts = []

        def __init__(self, handler, events):
            super().__init__(handler, events)
            self.language = language
            self._answers = list(answers)

        def listen(self, prompt, until, timeout):
            self.prompts.append(prompt)
            said = self._answers.pop(0) if self._answers else None
            if said is None:
                deadline = time.time() + timeout
                while not until() and time.time() < deadline:
                    time.sleep(0.01)
                return None
            return heard(said)

    return Listening


def entries(tmp_path, event):
    return [e for e in AuditLog(tmp_path / "audit.jsonl").entries() if e["event"] == event]


def test_a_spoken_yes_answers_the_question_and_is_recorded(tmp_path):
    loop = listening_loop(["Evet, sil."])
    loop.prompts = []
    session, events = make_session(tmp_path, asking_handler(), voice_loop=loop)
    assert session.mic_on()
    assert wait_for(events, "confirm")["spoken"] is True
    assert wait_for(events, "confirm_done")["answer"] == YES
    wait_for(events, "assistant_done")
    assert reply(events) == "deleted"
    assert loop.prompts == ["a.txt dosyasını sileyim mi? Evet ya da hayır deyin."]
    assert wait_for(events, "confirm_heard")["text"] == "Evet, sil."
    assert entries(tmp_path, "answer")[-1] == {**entries(tmp_path, "answer")[-1], "answer": YES, "via": "voice",
                                               "heard": "Evet, sil."}
    session.mic_off()


def test_a_spoken_yes_with_a_refusal_in_it_changes_nothing(tmp_path):
    session, events = make_session(tmp_path, asking_handler(), voice_loop=listening_loop(["Evet, yapma."]))
    assert session.mic_on()
    assert wait_for(events, "confirm_done")["answer"] == NO
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"
    session.mic_off()


def test_what_is_not_an_answer_is_asked_again(tmp_path):
    loop = listening_loop(["hmm", "Evet."])
    loop.prompts = []
    session, events = make_session(tmp_path, asking_handler(), voice_loop=loop)
    assert session.mic_on()
    assert wait_for(events, "confirm_done")["answer"] == YES
    assert loop.prompts[1] == "Anlayamadım. Evet ya da hayır deyin."
    session.mic_off()


def test_a_click_still_answers_a_spoken_question(tmp_path):
    session, events = make_session(tmp_path, asking_handler(), voice_loop=listening_loop([None]))
    assert session.mic_on()
    number = wait_for(events, "confirm")["id"]
    assert session.answer(number, False)
    assert wait_for(events, "confirm_done")["answer"] == NO
    assert entries(tmp_path, "answer")[-1]["via"] == "screen"
    session.mic_off()


def test_a_typed_turn_is_not_read_out(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    assert session.send_text("delete it")
    assert wait_for(events, "confirm")["spoken"] is False
    session.answer(wait_for(events, "confirm")["id"], False)
    wait_for(events, "assistant_done")


# ------------------------------------------------------------------ the loop's own listening

class Frames:
    """A microphone with a fixed number of frames; drained before listening."""

    def __init__(self, count):
        self.count, self.drained = count, 0

    def frames(self, stop):
        for _ in range(self.count):
            if stop.is_set():
                return
            yield object()

    def drain(self):
        self.drained += 1


def bare_loop(utterances, frames=10, texts=("Evet.",)):
    """A VoiceLoop without models: each `utterances` index is a frame that ends speech."""
    import types

    from voice.pipeline import VoiceEvents, VoiceLoop
    from voice.vad import VADEvent

    loop = VoiceLoop.__new__(VoiceLoop)
    loop.events, loop.player, loop._language = VoiceEvents(), None, "tr"
    loop._stop, loop._interrupted = threading.Event(), threading.Event()
    loop._mic = Frames(frames)
    loop.state = None
    pushed = []

    def push(frame):
        pushed.append(frame)
        if len(pushed) in utterances:
            return VADEvent.SPEECH_END, types.SimpleNamespace(audio=b"")
        return None, None

    loop.detector = types.SimpleNamespace(push=push, reset=lambda: None)
    said = list(texts)
    loop.transcriber = types.SimpleNamespace(transcribe=lambda audio: heard(said.pop(0)))
    loop._speak = lambda sentence, language, timings: loop.spoke.append(sentence) or True
    loop.spoke = []
    return loop


def test_the_loop_says_the_question_and_returns_what_it_heard():
    loop = bare_loop({3})
    assert loop.listen("Sileyim mi?", until=lambda: False, timeout=5).text == "Evet."
    assert loop.spoke == ["Sileyim mi?"]
    assert loop._mic.drained == 1          # its own voice, picked up by the microphone, is not the answer


def test_the_loop_skips_silence_heard_as_speech():
    loop = bare_loop({2, 4}, texts=("", "Hayır."))
    assert loop.listen("", until=lambda: False, timeout=5).text == "Hayır."


def test_the_loop_stops_listening_when_answered_elsewhere_or_stopped():
    assert bare_loop({5}).listen("", until=lambda: True, timeout=5) is None
    loop = bare_loop({5})
    loop._interrupted.set()
    assert loop.listen("", until=lambda: False, timeout=5) is None
    assert bare_loop({5}).listen("", until=lambda: False, timeout=0) is None
    loop = bare_loop({5})
    loop._mic = None                          # not running: nothing to listen with
    assert loop.listen("", until=lambda: False, timeout=5) is None
