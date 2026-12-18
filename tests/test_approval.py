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
    config.set_cancel_check(None)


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
    assert request["preview"] == content                     # the card shows all of what a yes allows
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
    # what the tool said is recorded for a no too (found in review)
    assert [e["event"] for e in log.entries()] == ["asked", "answer", "result"]
    assert log.entries()[-1]["result"] == "❌ Operation cancelled by user"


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
    assert "asks the user before anything changes" in asking and "do not ask for permission in your reply" in asking
    cannot = asking.split("What you cannot do yet:")[1]
    assert "delete files" not in cannot and "run commands" not in cannot and "download files" not in cannot
    assert "extract archives" not in cannot and "control a web browser" in cannot
    assert "call download_file" in asking and "call extract_archive" in asking
    assert "call execute_terminal_command" in asking
    # The terminal opt-in asks in the terminal: the prompt names no screen (found in review).
    assert "screen" not in asking.lower()
    assert "call execute_terminal_command" not in capability_statement([Tool("read_file"), Tool("write_file")])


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
        return f"✓ File written successfully: {file_path}"     # as tools.write_file says it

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
    for said in ("I have not changed any file.", "Dosya silinmedi.", "I will create the file.",
                 "No file was created.", "No notes.txt was created."):    # "notes.txt" is one word
        assert not claims_change(said), said
    assert claims_change("I created a.txt, but b.txt was not deleted.")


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


# ------------------------------------------------------------------ found in review (Qodo, #11)

def real_tools():
    pytest.importorskip("langchain")
    pytest.importorskip("py7zr")
    pytest.importorskip("bs4")
    import tools
    return tools


def test_halcyons_own_data_is_never_a_target(tmp_path):
    tools = real_tools()
    data = tmp_path / "Halcyon"
    log = AuditLog(data / "audit.jsonl")
    told = []
    ask, questions = asked_by(YES)
    config.set_approval_callback(Approvals(ask, log, tell=told.append, protected=(data,)))
    log.write({"event": "earlier"})
    (data / "history.db").write_text("chats", encoding="utf-8")

    alias = tmp_path / "elsewhere" / ".." / "HALCYON" / "audit.jsonl"     # another spelling of the same file
    for call, arguments in [(tools.write_file, {"file_path": str(alias), "content": "{}"}),
                            (tools.append_to_file, {"file_path": str(data / "audit.jsonl"), "content": "{}"}),
                            (tools.delete_file, {"file_path": str(data / "history.db")})]:
        if call is tools.write_file and not (tmp_path / "HALCYON").exists():
            alias = data / "audit.jsonl"           # a case-sensitive file system: the plain spelling
            arguments["file_path"] = str(alias)
        assert "cancelled" in call.invoke(arguments)
    assert questions == []                          # refused before anyone could say yes
    assert (data / "history.db").read_text(encoding="utf-8") == "chats"
    assert log.entries()[0]["event"] == "earlier"
    assert [e["event"] for e in log.entries()[1:]] == ["refused"] * 3
    assert all(e.get("refused") for e in told if e["type"] == "confirm")


@pytest.mark.parametrize("name", ["NUL", "nul.txt", "COM1.log", "con"])
def test_a_device_name_is_not_a_file(tmp_path, name):
    ask, questions = asked_by(YES)
    approvals = Approvals(ask, AuditLog(tmp_path / "audit.jsonl"))
    approvals.note_call("write_file", {"file_path": name, "content": "x"})
    assert approvals("Create File", f"Path: {tmp_path / name}\nSize: 1 bytes") is False
    assert questions == []


def test_a_folder_is_not_a_file_to_write(tmp_path):
    ask, questions = asked_by(YES)
    approvals = Approvals(ask, AuditLog(tmp_path / "audit.jsonl"))
    approvals.note_call("write_file", {"file_path": "sub", "content": "x"})
    (tmp_path / "sub").mkdir()
    assert approvals("Overwrite File", f"Path: {tmp_path / 'sub'}") is False
    assert questions == []


def test_content_too_long_to_show_in_full_is_not_asked(tmp_path):
    from core.approval import PREVIEW_CHARS

    ask, questions = asked_by(YES)
    approvals = Approvals(ask, AuditLog(tmp_path / "audit.jsonl"))
    approvals.note_call("write_file", {"file_path": "a.txt", "content": "x" * (PREVIEW_CHARS + 1)})
    assert approvals("Create File", f"Path: {tmp_path / 'a.txt'}") is False
    assert questions == []
    approvals.note_call("write_file", {"file_path": "a.txt", "content": "x" * PREVIEW_CHARS})
    assert approvals("Create File", f"Path: {tmp_path / 'a.txt'}") is True
    assert questions[0]["preview"] == "x" * PREVIEW_CHARS


def test_a_link_shows_where_the_change_really_lands(tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("x", encoding="utf-8")
    link = tmp_path / "link.txt"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make links")
    ask, questions = asked_by(NO)
    Approvals(ask, AuditLog(tmp_path / "audit.jsonl"))("Overwrite File", f"Path: {link}")
    assert f"Really: {real.resolve()}" in questions[0]["details"]


def test_a_yes_to_create_never_replaces_a_file_that_appeared_meanwhile(tmp_path):
    tools = real_tools()
    target = tmp_path / "new.txt"

    def ask(request):
        target.write_text("someone else's", encoding="utf-8")     # created while the card was open
        return YES

    config.set_approval_callback(Approvals(ask, AuditLog(tmp_path / "audit.jsonl")))
    assert "Not written" in tools.write_file.invoke({"file_path": str(target), "content": "mine"})
    assert target.read_text(encoding="utf-8") == "someone else's"


def test_sizes_are_bytes_and_sensitive_files_are_named_in_any_case(tmp_path):
    tools = real_tools()
    ask, questions = asked_by(NO)
    config.set_approval_callback(Approvals(ask, AuditLog(tmp_path / "audit.jsonl")))
    tools.write_file.invoke({"file_path": str(tmp_path / "a.txt"), "content": "şş"})
    assert "Size: 4 bytes" in questions[-1]["details"]
    tools.write_file.invoke({"file_path": str(tmp_path / "RUN.BAT"), "content": "x"})
    assert questions[-1]["operation"] == "Write Sensitive File"
    tools.append_to_file.invoke({"file_path": str(tmp_path / "start.cmd"), "content": "ı"})
    assert questions[-1]["operation"] == "Append to Sensitive File"
    assert "Size: 2 bytes" in questions[-1]["details"]


def test_the_page_hears_the_answer_as_recorded_and_then_the_result(tmp_path):
    told = []
    log = AuditLog(tmp_path / "audit.jsonl")
    approvals = Approvals(asked_by(YES)[0], log, tell=told.append)
    approvals.note_call("delete_file", {"file_path": "a.txt"})
    assert approvals("Delete File", "Path: a.txt")
    approvals.note_result("delete_file", "✓ File deleted successfully: a.txt")
    assert [e["type"] for e in told] == ["confirm_done", "confirm_result"]
    assert told[1] == {"type": "confirm_result", "id": 1, "result": "✓ File deleted successfully: a.txt",
                       "recorded": True}

    class Breaks(AuditLog):
        def write(self, entry):
            if entry["event"] != "asked":
                raise ValueError("cannot encode")         # not only OSError (found in review)
            super().write(entry)

    told.clear()
    approvals = Approvals(asked_by(YES)[0], Breaks(tmp_path / "b.jsonl"), tell=told.append)
    approvals.note_call("delete_file", {"file_path": "a.txt"})
    assert approvals("Delete File", "Path: a.txt") is False      # a yes that cannot be recorded
    assert told[-1] == {"type": "confirm_done", "id": 1, "answer": "error"}
    approvals.note_result("delete_file", "❌ Operation cancelled by user")
    assert told[-1]["recorded"] is False


def test_a_log_that_cannot_encode_is_a_no_not_the_terminal(tmp_path):
    class Breaks(AuditLog):
        def write(self, entry):
            raise UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")

    ask, questions = asked_by(YES)
    approvals = Approvals(ask, Breaks(tmp_path / "a.jsonl"))
    approvals.note_call("write_file", {"file_path": "a.txt", "content": "\ud800"})
    assert approvals("Create File", "Path: a.txt") is False
    assert questions == []


def test_both_questions_of_a_sensitive_write_get_its_result(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    answers = iter([YES, NO])
    approvals = Approvals(lambda request: next(answers), log)
    approvals.note_call("write_file", {"file_path": "x.bat", "content": "x"})
    approvals("Write Sensitive File", "Path: x.bat")
    approvals("Create File", "Path: x.bat")
    approvals.note_result("write_file", "❌ Operation cancelled by user")
    result = log.entries()[-1]
    assert result["id"] == 2 and result["ids"] == [1, 2]


def test_each_run_is_told_apart_in_the_log(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for _ in range(2):
        Approvals(asked_by(NO)[0], log)("Delete File", "Path: a.txt")
    first, second = log.entries()[0], log.entries()[2]
    assert first["id"] == second["id"] == 1
    assert first["run"] != second["run"]


def test_without_history_nothing_is_left_on_disk(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl", keep=False)
    approvals = Approvals(asked_by(NO)[0], log)
    approvals.note_call("write_file", {"file_path": "a.txt", "content": "private text"})
    approvals("Create File", "Path: a.txt")
    assert not (tmp_path / "audit.jsonl").exists()
    assert [e["event"] for e in log.entries()] == ["asked", "answer"]


def test_the_log_is_the_owners_only_on_posix(tmp_path, monkeypatch):
    import core.approval as approval

    modes = []
    monkeypatch.setattr(approval, "_owner_only", lambda path, mode: modes.append((path, mode)))
    AuditLog(tmp_path / "data" / "audit.jsonl").write({"event": "x"})
    assert modes == [(tmp_path / "data", 0o700), (tmp_path / "data" / "audit.jsonl", 0o600)]
    if approval.os.name == "posix":
        monkeypatch.undo()
        AuditLog(tmp_path / "p" / "audit.jsonl").write({"event": "x"})
        assert (tmp_path / "p" / "audit.jsonl").stat().st_mode & 0o077 == 0


def test_an_allow_after_stop_is_not_taken(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    session.send_text("delete a.txt")
    number = wait_for(events, "confirm")["id"]
    assert session.stop()
    assert session.answer(number, True) is False
    wait_for(events, "assistant_done")
    assert wait_for(events, "confirm_done")["answer"] == STOPPED
    assert "deleted" not in reply(events)


def test_a_question_is_answered_once(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    session.send_text("delete a.txt")
    number = wait_for(events, "confirm")["id"]
    assert session.answer(number, False) is True
    assert session.answer(number, True) is False
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"


def test_the_wait_is_the_brokers_constant():
    from core.approval import ANSWER_SECONDS
    from ui.session import Session

    assert Session.answer_seconds == ANSWER_SECONDS


def test_asking_how_is_not_asking_for_it():
    from core.llm import asks_for_change

    assert not asks_for_change("How do I delete a file in Windows?")
    assert not asks_for_change("Bir dosyayı nasıl silerim?")
    assert asks_for_change("Can you delete old.txt?")


def test_a_claim_after_a_read_is_held_too():
    from langchain_core.tools import tool
    from test_llm_tool_loop import make_llm, text, tool_call

    @tool
    def read_file(file_path: str) -> str:
        """Read a file."""
        return "old text"

    llm = make_llm([[tool_call("read_file", file_path="C:/t/n.txt")],
                    [text("Dosyayı güncelledim.")],
                    [tool_call("write_file", file_path="C:/t/n.txt", content="x")],
                    [text("Yazdım.")]], tools=[*file_tools(), read_file])
    shown = "".join(llm.stream("C:/t/n.txt dosyasını oku ve güncelle", language="tr"))
    assert "güncelledim" not in shown
    assert shown.endswith("Yazdım.")


def test_a_stop_wins_over_an_allow_that_arrives_with_it(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    session.send_text("delete a.txt")
    number = wait_for(events, "confirm")["id"]
    with session._lock:                   # both land before the question looks again
        waiter, box, _ = session._questions[number]
        session._stopping = True
        box.append(YES)
        waiter.set()
    wait_for(events, "assistant_done")
    assert wait_for(events, "confirm_done")["answer"] == STOPPED
    assert "deleted" not in reply(events)


def test_the_window_guards_its_own_folder(tmp_path):
    def handler(transcript):
        callback = config.get_approval_callback()
        callback.note_call("delete_file", {"file_path": str(tmp_path / "history.db")})
        yield "deleted" if callback("Delete File", f"Path: {tmp_path / 'history.db'}") else "kept"

    session, events = make_session(tmp_path, handler)
    session.send_text("delete my chats")
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"
    assert "Halcyon's own data" in wait_for(events, "confirm")["refused"]


# ------------------------------------------------------------------ found in Qodo's second look

def linked_folder(tmp_path):
    """A folder reached through a link: a junction on Windows (no admin needed), a symlink elsewhere."""
    import os
    import subprocess

    real, link = tmp_path / "real", tmp_path / "link"
    real.mkdir()
    if os.name == "nt":
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True)
        if made.returncode:
            pytest.skip("cannot make a junction here")
    else:
        link.symlink_to(real, target_is_directory=True)
    return real, link


def test_the_card_names_the_file_the_tool_really_opens(tmp_path):
    tools = real_tools()
    real, link = linked_folder(tmp_path)
    ask, questions = asked_by(YES)
    config.set_approval_callback(Approvals(ask, AuditLog(tmp_path / "audit.jsonl")))

    assert "successfully" in tools.write_file.invoke({"file_path": str(link / "a.txt"), "content": "x"})
    assert tools.append_to_file.invoke({"file_path": str(link / "a.txt"), "content": "y"})
    (real / "b.txt").write_text("b", encoding="utf-8")
    assert "successfully" in tools.delete_file.invoke({"file_path": str(link / "b.txt")})
    for question in questions:
        shown = target_of_question(question)
        assert shown.parent.resolve() == real.resolve() and shown.parent == real.resolve(), question
    assert (real / "a.txt").read_text(encoding="utf-8") == "xy"
    assert not (real / "b.txt").exists()


def target_of_question(question):
    from core.approval import target_of
    return target_of(question["details"])


def test_the_stop_button_ends_a_spoken_question(tmp_path):
    session, events = make_session(tmp_path, asking_handler(), voice_loop=listening_loop([None]))
    session.assistant.llm.cancel = session.assistant.llm._cancel.set
    assert session.stop() is False                 # nothing to stop yet
    assert session.mic_on()
    wait_for(events, "confirm")
    assert session.stop() is True
    assert wait_for(events, "confirm_done")["answer"] == STOPPED
    wait_for(events, "assistant_done")
    assert reply(events) == "kept"
    session.mic_off()


# ------------------------------------------------------------------ after a no

def test_a_change_declined_is_not_reported_as_made():
    """Measured: "Dosya oluşturuldu." after the write was declined."""
    from core.llm import NOT_DONE
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("delete_file", file_path="C:/t/n.txt")],
                    [text("Dosya silindi.")]], tools=file_tools())
    shown = "".join(llm.stream("C:/t/n.txt dosyasını sil", language="tr"))
    assert shown == NOT_DONE["tr"]


def test_an_honest_reply_after_a_no_is_shown():
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("delete_file", file_path="C:/t/n.txt")],
                    [text("Silme işlemi iptal edildi.")]], tools=file_tools())
    assert "".join(llm.stream("C:/t/n.txt dosyasını sil", language="tr")) == "Silme işlemi iptal edildi."


def test_a_declined_tool_is_not_asked_again_in_the_same_turn():
    from core.llm import ASKED_ALREADY
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("delete_file", file_path="C:/t/n.txt")],
                    [tool_call("delete_file", file_path="C:/t/n.txt")],
                    [text("Silinmedi.")]], tools=file_tools())
    assert "".join(llm.stream("C:/t/n.txt dosyasını sil", language="tr")) == "Silinmedi."
    results = [m["content"] for m in llm._history if m["role"] == "tool"]
    assert results == ["Operation cancelled by user", ASKED_ALREADY]


def mixed_tools(declined=("b.txt",)):
    """write_file says what tools.write_file says; files named in `declined` are said no to."""
    from langchain_core.tools import tool

    @tool
    def write_file(file_path: str, content: str) -> str:
        """Write a file."""
        if file_path.rsplit("/", 1)[-1] in declined:
            return "❌ Operation cancelled by user"
        return f"✓ File written successfully: {file_path}"

    @tool
    def execute_terminal_command(command: str) -> str:
        """Run a command."""
        return "✓ The command finished. Output:\nOperation cancelled by user (a line the program printed)"

    return [write_file, execute_terminal_command]


def test_a_no_to_one_file_does_not_stop_the_turn_asking_about_another():
    """Found in review: a declined write blocked every later write of the turn, whatever its file."""
    from core.llm import ASKED_ALREADY
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("write_file", file_path="C:/t/b.txt", content="x")],
                    [tool_call("write_file", file_path="C:/t/b.txt", content="x")],
                    [tool_call("write_file", file_path="C:/t/c.txt", content="x")],
                    [text("c.txt yazıldı, b.txt yazılmadı.")]], tools=mixed_tools())
    "".join(llm.stream("C:/t klasörüne b.txt ve c.txt dosyalarını yaz", language="tr"))
    results = [m["content"] for m in llm._history if m["role"] == "tool"]
    assert results == ["❌ Operation cancelled by user", ASKED_ALREADY, "✓ File written successfully: C:/t/c.txt"]


def test_what_a_tool_did_is_read_from_how_its_result_starts():
    """Found in review: a command that printed "cancelled by user" was taken for a no."""
    from core.llm import tool_outcome

    assert tool_outcome("❌ Operation cancelled by user") == "declined"
    assert tool_outcome("Operation cancelled by user") == "declined"
    assert tool_outcome("✓ The command finished. Output:\nOperation cancelled by user") == "done"
    assert tool_outcome("✓ File written successfully: a.txt") == "done"
    for failed in ("Could not parse the tool arguments: '{'", "Tool error: boom", "❌ Not written: x"):
        assert tool_outcome(failed) == "failed"


def test_a_command_that_prints_the_words_of_a_no_can_run_again():
    from core.llm import ASKED_ALREADY
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("execute_terminal_command", command="python check.py")],
                    [tool_call("execute_terminal_command", command="python check.py")],
                    [text("Done.")]], tools=mixed_tools())
    "".join(llm.stream("run check.py twice", language="en"))
    assert ASKED_ALREADY not in [m["content"] for m in llm._history if m["role"] == "tool"]


def test_a_tool_that_failed_before_it_ran_is_not_a_change():
    """Found in review: arguments that could not be read counted as a change made."""
    from core.llm import NOT_DONE
    from test_llm_tool_loop import make_llm, text

    broken = {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "write_file", "arguments": "{not json"}}]}
    llm = make_llm([[{"message": broken}], [text("The file has been created.")]], tools=mixed_tools())
    assert "".join(llm.stream("Create the file C:/t/a.txt", language="en")) == NOT_DONE["en"]


def test_when_part_of_it_was_done_the_reply_says_which_part():
    """Found in review: one change made let a reply claim the declined one too."""
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("write_file", file_path="C:/t/a.txt", content="x")],
                    [tool_call("write_file", file_path="C:/t/b.txt", content="x")],
                    [text("Both files have been written.")]], tools=mixed_tools())
    shown = "".join(llm.stream("Write the files C:/t/a.txt and C:/t/b.txt", language="en"))
    assert shown.startswith("Only part of it was done, sir.")
    assert "Done: a.txt (write)." in shown and "succeed: b.txt (write)." in shown


def test_an_honest_english_no_after_a_decline_is_shown():
    """Found in review: "No file was created." was taken for a claim and replaced."""
    from test_llm_tool_loop import make_llm, text, tool_call

    llm = make_llm([[tool_call("write_file", file_path="C:/t/b.txt", content="x")],
                    [text("No file was created, because you declined. I can try another name.")]],
                   tools=mixed_tools())
    shown = "".join(llm.stream("Create the file C:/t/b.txt", language="en"))
    assert shown == "No file was created, because you declined. I can try another name."


# ------------------------------------------------------------------ the record in the settings

def test_the_settings_show_each_question_once_newest_first(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    answers = iter([YES, NO])
    approvals = Approvals(lambda request: next(answers), log)
    approvals.note_call("write_file", {"file_path": "a.txt", "content": "x"})
    assert approvals("Create File", "Path: C:/w/a.txt\nSize: 1 bytes")
    approvals.note_result("write_file", "✓ File written successfully: C:/w/a.txt\nmore")
    assert not approvals("Delete File", "Path: C:/w/b.txt")
    with open(log.path, "a", encoding="utf-8") as f:
        f.write("not json\n")                                   # a damaged line is skipped
    newest, oldest = log.recent()
    assert newest["operation"] == "Delete File" and newest["answer"] == NO and newest["result"] == ""
    assert oldest["operation"] == "Create File" and oldest["answer"] == YES
    assert oldest["details"] == "Path: C:/w/a.txt\nSize: 1 bytes"
    assert oldest["result"] == "✓ File written successfully: C:/w/a.txt"    # the first line only
    assert len(log.recent(limit=1)) == 1


def test_the_settings_say_what_was_refused_and_what_the_chat_allowed(tmp_path):
    from core.approval import ALWAYS

    log = AuditLog(tmp_path / "audit.jsonl", keep=False)          # kept in memory: shown all the same
    approvals = Approvals(lambda request: ALWAYS, log)
    assert approvals("Append to File", "Path: C:/w/a.txt") and approvals("Append to File", "Path: C:/w/a.txt")
    log.write({"run": "r", "event": "refused", "id": 9, "operation": "Delete File", "details": "Path: C:/Windows",
               "reason": "a system folder"})
    refused, allowed, first = log.recent()
    assert refused["answer"] == "refused" and refused["result"] == "a system folder"
    assert allowed["via"] == "allowed for this chat" and first["answer"] == YES
    assert not (tmp_path / "audit.jsonl").exists()


def test_the_window_reads_the_record_through_the_session(tmp_path):
    session, events = make_session(tmp_path, asking_handler())
    assert session.approval_history() == []
    session.send_text("delete a.txt")
    session.answer(wait_for(events, "confirm")["id"], True)
    wait_for(events, "assistant_done")
    (record,) = session.approval_history()
    assert record["operation"] == "Delete File" and record["answer"] == YES
