"""
Tests for what the window talks to (ui/session.py) and the bridge the page calls (ui/app.py).

No window, no model, no microphone: the assistant is a fake that answers with fixed text, and
the voice loop is a fake that plays a scripted turn. What is checked is what the page sees -
the events, in order - and the rules that keep one conversation at a time.
"""

import os
import pathlib
import threading
import time

import pytest

from ui.app import Bridge
from ui.session import Assistant, Session


class FakeLLM:
    max_tool_rounds = 4


class FakeController:
    def __init__(self):
        self.spoken = True
        self.current = type("Mode", (), {"key": "general"})()

    def status(self):
        return "mode: general | request: chat tier 0"

    def set_spoken(self, spoken):
        self.spoken = spoken


def answer(transcript):
    yield "Hello "
    yield "there."


def slow_answer(transcript):
    time.sleep(0.3)
    yield "done"


def failing_answer(transcript):
    yield "Half"
    raise RuntimeError("model went away")


def make(handler=answer, voice_loop=None):
    events = []
    controller = FakeController()
    assistant = Assistant(llm=FakeLLM(), handler=handler, controller=controller,
                          make_voice_loop=voice_loop, describe={"model": "fake:1b", "hardware": "fake GPU"})
    session = Session(events.append, build=lambda: assistant)
    session.start().join(2)
    return session, events, assistant



def settle(session, timeout=5.0):
    """Wait until nothing owns the model. assistant_done is sent just before the reply lets go of
    it, so a fixed short sleep was not enough on a slow CI machine (Windows, December 2026)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with session._lock:
            if session._idle():
                return
        time.sleep(0.01)
    raise AssertionError("the session stayed busy")

def wait_for(events, kind, count=1, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if sum(1 for e in events if e["type"] == kind) >= count:
            return
        time.sleep(0.01)
    raise AssertionError(f"no {kind} event in {events}")


# ------------------------------------------------------------------- loading

def test_loading_is_shown_and_then_ready_with_what_was_loaded():
    _, events, _ = make()
    assert events[0] == {"type": "state", "state": "loading", "detail": "Loading the model"}
    assert {"type": "info", "model": "fake:1b", "hardware": "fake GPU", "mode": "general",
            "history": False} in events
    assert events[-1] == {"type": "state", "state": "ready"}


def test_a_model_that_cannot_load_is_shown_as_an_error_not_a_crash():
    events = []

    def broken():
        raise RuntimeError("Ollama is not running")

    Session(events.append, build=broken).start().join(2)
    assert {"type": "state", "state": "error", "detail": "Ollama is not running"} in events
    assert events[-1] == {"type": "start_failed", "reason": "other", "detail": "Ollama is not running", "model": ""}


def test_a_start_that_failed_can_be_tried_again_once_at_a_time():
    from core.ollama_server import NO_MODEL, StartProblem

    events, tries, gate = [], [], threading.Event()
    closed = []

    def build():
        tries.append(1)
        if len(tries) == 1:
            raise StartProblem(NO_MODEL, "not pulled", model="qwen3.5:9b")
        gate.wait(5)
        return Assistant(llm=FakeLLM(), handler=answer, controller=FakeController(), close=lambda: closed.append(1))

    session = Session(events.append, build=build)
    session.start().join(2)
    assert events[-1] == {"type": "start_failed", "reason": "model_missing", "detail": "not pulled",
                          "model": "qwen3.5:9b"}
    assert session.retry() and not session.retry()          # a second press while it is trying
    gate.set()
    wait_for(events, "info")
    wait_for(events, "state", count=4)
    assert events[-1] == {"type": "state", "state": "ready"} and len(tries) == 2
    assert not session.retry()                              # it runs: nothing to try
    session.close()
    assert closed == [1]                                    # what was started for it ends with the window


def test_a_window_closed_while_the_model_loads_ends_what_was_started():
    gate, closed = threading.Event(), []

    def build():
        gate.wait(5)
        return Assistant(llm=FakeLLM(), handler=answer, controller=FakeController(), close=lambda: closed.append(1))

    session = Session(lambda event: None, build=build)
    loading = session.start()
    session.close()
    gate.set()
    loading.join(5)
    assert closed == [1] and session.assistant is None and not session.retry()


def test_only_halcyons_own_setup_can_be_opened(monkeypatch):
    from ui import app

    opened = []
    assert app.open_setup("win32", opened.append)
    assert [pathlib.Path(p).name for p in opened] == ["install.bat"]
    assert not app.open_setup("linux", opened.append) and len(opened) == 1
    assert Bridge().retry() is False                       # no session: nothing to start


# ---------------------------------------------------------------------- text

def test_a_typed_message_comes_back_as_events_in_order():
    session, events, _ = make()
    start = len(events)
    assert session.send_text("  hi  ")
    wait_for(events, "assistant_done")
    wait_for(events, "state", count=3)
    kinds = [(e["type"], e.get("state") or e.get("text") or e.get("status")) for e in events[start:]]
    assert kinds == [("user", "hi"), ("state", "thinking"), ("assistant_start", None), ("delta", "Hello "),
                     ("delta", "there."), ("assistant_done", "mode: general | request: chat tier 0"),
                     ("state", "ready")]


def test_a_typed_turn_gets_the_typed_setup():
    from core.llm import TYPED_TOOL_ROUNDS

    session, events, assistant = make()
    session.send_text("hi")
    wait_for(events, "assistant_done")
    assert assistant.llm.max_tool_rounds == TYPED_TOOL_ROUNDS
    assert assistant.controller.spoken is False


def test_one_reply_at_a_time():
    session, events, _ = make(handler=slow_answer)
    assert session.send_text("first")
    assert not session.send_text("second")              # still writing the first
    wait_for(events, "assistant_done")
    settle(session)
    assert session.send_text("third")


def test_nothing_is_sent_before_the_model_is_loaded_or_when_empty():
    events = []
    gate = threading.Event()
    session = Session(events.append, build=lambda: (gate.wait(2), Assistant(llm=FakeLLM(), handler=answer))[1])
    session.start()
    assert not session.send_text("too early")
    gate.set()
    time.sleep(0.1)
    assert not session.send_text("   ")


def test_a_reply_that_fails_half_way_says_so_and_the_session_carries_on():
    session, events, _ = make(handler=failing_answer)
    session.send_text("hi")
    wait_for(events, "assistant_done")
    assert any(e["type"] == "error" and "model went away" in e["message"] for e in events)
    settle(session)
    assert session.send_text("again")


# --------------------------------------------------------------------- voice

class FakeVoiceLoop:
    """Plays one spoken turn through the events, then waits until stopped."""

    def __init__(self, handler, events):
        self.handler, self.events = handler, events
        self.stopped = threading.Event()
        self.closed = False

    def run(self):
        from voice.pipeline import State
        from voice.stt import Transcript

        self.events.emit("on_state", State.LISTENING)
        transcript = Transcript(text="what time is it", language="en", language_probability=1.0,
                                duration_ms=0, latency_ms=0)
        self.events.emit("on_user", transcript)
        self.events.emit("on_state", State.RESPONDING)
        for delta in self.handler(transcript):
            self.events.emit("on_response_delta", delta)
        self.events.emit("on_response_done", "Hello there.")
        self.events.emit("on_state", State.LISTENING)
        self.stopped.wait(3)

    def stop(self):
        self.stopped.set()

    def close(self):
        self.closed = True


def test_the_microphone_turns_a_spoken_turn_into_the_same_events():
    loops = []

    def voice_loop(handler, events):
        loops.append(FakeVoiceLoop(handler, events))
        return loops[-1]

    session, events, assistant = make(voice_loop=voice_loop)
    start = len(events)
    assert session.mic_on()
    wait_for(events, "assistant_done")
    seen = [(e["type"], e.get("state") or e.get("text") or e.get("via")) for e in events[start:]]
    assert ("user", "what time is it") in seen
    assert ("state", "listening") in seen and ("state", "thinking") in seen
    assert [e["text"] for e in events[start:] if e["type"] == "delta"] == ["Hello ", "there."]
    assert assistant.controller.spoken is True                    # a spoken turn gets the spoken setup
    assert not session.send_text("typed while listening")         # one conversation at a time
    assert not session.mic_on()                                    # already on
    assert session.mic_off()
    wait_for(events, "state", count=len([e for e in events if e["type"] == "state"]) + 1)
    assert loops[0].closed


def test_the_microphone_is_never_opened_by_the_session_itself():
    opened = []
    session, events, _ = make(voice_loop=lambda h, e: opened.append(1) or FakeVoiceLoop(h, e))
    session.send_text("hi")
    wait_for(events, "assistant_done")
    assert opened == []


# --------------------------------------------------------------------- bridge

class FakeWindow:
    def __init__(self):
        self.scripts = []

    def evaluate_js(self, script):
        self.scripts.append(script)


def test_events_before_the_page_is_ready_are_kept_and_sent_in_order():
    bridge = Bridge()
    bridge._attach(FakeWindow(), None)
    bridge.emit({"type": "state", "state": "loading"})
    bridge.emit({"type": "state", "state": "ready"})
    assert bridge._window.scripts == []
    bridge.ready()
    assert len(bridge._window.scripts) == 2
    assert '"loading"' in bridge._window.scripts[0] and '"ready"' in bridge._window.scripts[1]
    bridge.emit({"type": "delta", "text": "x"})
    assert '"delta"' in bridge._window.scripts[2]


def test_text_from_the_model_cannot_break_out_of_the_script_it_is_sent_in():
    bridge = Bridge()
    bridge._attach(FakeWindow(), None)
    bridge.ready()
    bridge.emit({"type": "delta", "text": '"); alert(1); ("</script>'})
    script = bridge._window.scripts[0]
    assert script.startswith("window.halcyon && window.halcyon.receive(") and script.endswith(")")
    assert '\\"); alert(1); (\\"' in script                   # quotes escaped by JSON


def test_the_page_cannot_act_before_there_is_a_session():
    bridge = Bridge()
    assert bridge.send("hi") is False and bridge.mic(True) is False


def test_the_page_sees_only_the_calls_it_needs():
    """pywebview exposes every public attribute to the page and walks into it."""
    public = {name for name in vars(Bridge()) if not name.startswith("_")} |              {name for name in dir(Bridge) if not name.startswith("_")}
    assert public == {"ready", "send", "mic", "emit", "chats", "new_chat", "open_chat", "rename_chat",
                      "pin_chat", "delete_chat", "settings", "stop", "answer",
                      "open_link", "search_chats", "delete_all_chats", "open_data_folder",
                      "retry", "open_setup", "modes", "set_mode", "export_chat",
                      "facts", "add_fact", "delete_fact", "delete_all_facts",
                      "open_project", "save_project", "delete_project", "move_chat", "pick_folder", "connections", "save_connections", "set_wake_word", "set_theme", "approval_history",
                      "set_attached", "set_address"}


def test_the_title_bar_takes_the_colours_of_the_page():
    """Read from the style sheet, so the two cannot drift apart. Windows wants 0x00bbggrr."""
    import re
    import types

    from ui.app import WEB, colour_title_bar

    css = (WEB / "style.css").read_text(encoding="utf-8")
    light, dark = re.findall(r"^  --bg: #([0-9a-f]{6});", css, re.M)
    window = types.SimpleNamespace(native=types.SimpleNamespace(Handle=types.SimpleNamespace(ToInt64=lambda: 42)))
    for is_dark, back in ((False, light), (True, dark)):
        asked = {}
        assert colour_title_bar(window, is_dark, lambda handle, name, value: asked.update({name: (handle, value)}))
        assert asked[20] == (42, int(is_dark))
        assert asked[35] == (42, int(back[4:6] + back[2:4] + back[0:2], 16))


def test_the_window_opens_in_the_theme_that_was_picked_in_it(tmp_path, monkeypatch):
    """Found in review of #34: Light picked on a dark Windows opened dark, then turned light."""
    import ui.app as app

    folder = str(tmp_path / "Halcyon")
    for windows_dark in (True, False):
        monkeypatch.setattr(app, "system_dark", lambda: windows_dark)
        assert app.starts_dark(folder) is windows_dark                 # nothing picked yet
        for picked in (True, False):
            Bridge(data_folder=folder).set_theme(picked, True)
            assert app.starts_dark(folder) is picked
        Bridge(data_folder=folder).set_theme(True, False)               # following Windows again
        assert app.starts_dark(folder) is windows_dark
    (tmp_path / "Halcyon" / app.THEME_FILE).write_bytes(b"\xff\xfe")     # unreadable: as if nothing was picked
    assert app.starts_dark(folder) is False


def test_a_window_that_is_not_drawn_yet_keeps_its_title_bar():
    import types

    from ui.app import colour_title_bar

    assert Bridge().set_theme(True) is False
    assert colour_title_bar(types.SimpleNamespace(native=None), True, lambda *a: None) is False


def test_the_window_opens_the_page_by_a_plain_file_address():
    """WebView2 reads a query string as part of the file name: index.html?demo=1 was "File not found"."""
    from ui.app import page_url

    url = page_url()
    assert url.startswith("file:") and url.endswith("/index.html") and "?" not in url


def test_the_page_gets_its_language_and_demo_setting_from_the_bridge():
    settings = Bridge(language="tr", demo=True, data_folder="D:/h").settings()
    assert {k: settings[k] for k in ("language", "demo", "data_folder")} == {
        "language": "tr", "demo": True, "data_folder": "D:/h"}
    assert Bridge().settings()["language"] == "en" and Bridge().settings()["demo"] is False


# ------------------------------------------------------------------ found in Qodo's review of #5

def test_the_microphone_cannot_start_while_a_typed_reply_is_written():
    loops = []
    session, events, _ = make(handler=slow_answer, voice_loop=lambda h, e: loops.append(1) or FakeVoiceLoop(h, e))
    assert session.send_text("hi")
    assert not session.mic_on()
    wait_for(events, "assistant_done")
    assert loops == []


def test_two_microphone_requests_at_once_start_one_loop():
    built = []
    gate = threading.Event()

    def voice_loop(handler, events):
        gate.wait(1)                          # hold the first start open while the second arrives
        built.append(FakeVoiceLoop(handler, events))
        return built[-1]

    session, events, _ = make(voice_loop=voice_loop)
    results = []
    threads = [threading.Thread(target=lambda: results.append(session.mic_on())) for _ in range(2)]
    for thread in threads:
        thread.start()
    time.sleep(0.1)
    gate.set()
    for thread in threads:
        thread.join(2)
    assert sorted(results) == [False, True] and len(built) == 1
    session.mic_off()


def test_the_page_hears_the_microphone_go_on_and_off_even_after_an_error():
    class BrokenLoop(FakeVoiceLoop):
        def run(self):
            raise RuntimeError("no input device")

    session, events, _ = make(voice_loop=lambda h, e: BrokenLoop(h, e))
    assert session.mic_on()
    wait_for(events, "mic", count=2)
    mics = [e["on"] for e in events if e["type"] == "mic"]
    assert mics == [True, False]
    assert any("no input device" in e.get("message", "") for e in events)
    settle(session)
    assert session.send_text("typing works again")


def test_speech_starting_wakes_the_gpu_as_the_terminal_loop_does():
    woken = []

    class SpeakingLoop(FakeVoiceLoop):
        def run(self):
            self.events.emit("on_speech_start")
            self.stopped.wait(1)

    session, events, assistant = make(voice_loop=lambda h, e: SpeakingLoop(h, e))
    assistant.llm.prewarm = lambda: woken.append(1)
    session.mic_on()
    time.sleep(0.1)
    session.mic_off()
    assert woken == [1]


def test_an_event_emitted_while_the_page_catches_up_comes_after_the_ones_it_was_waiting_for():
    class SlowWindow(FakeWindow):
        def evaluate_js(self, script):
            super().evaluate_js(script)
            if len(self.scripts) == 1:
                late = threading.Thread(target=bridge.emit, args=({"type": "state", "state": "thinking"},))
                late.start()
                late.join(0.2)              # blocked until the backlog is out

    bridge = Bridge()
    bridge._attach(SlowWindow(), None)
    bridge.emit({"type": "state", "state": "loading"})
    bridge.emit({"type": "state", "state": "ready"})
    bridge.ready()
    time.sleep(0.3)
    order = [s.split('"state": "')[1].split('"')[0] for s in bridge._window.scripts]
    assert order == ["loading", "ready", "thinking"]


def test_the_page_is_told_which_whisper_the_microphone_got():
    def voice_loop(handler, events):
        assistant.describe["speech"] = "small"
        return FakeVoiceLoop(handler, events)

    session, events, assistant = make(voice_loop=voice_loop)
    assert session.mic_on()
    wait_for(events, "info", count=2)
    assert [e for e in events if e["type"] == "info"][-1]["speech"] == "small"
    session.mic_off()


# ------------------------------------------------------------- stop and activity

class CancellableLLM(FakeLLM):
    def __init__(self):
        self.cancelled = threading.Event()
        self.on_tool = None

    def cancel(self):
        self.cancels = getattr(self, "cancels", 0) + 1
        self.cancelled.set()

    def clear_cancel(self):
        self.cancelled.clear()


def test_the_stop_button_ends_a_typed_reply_and_says_so():
    def long_answer(transcript):
        for word in ["one ", "two ", "three ", "four "]:
            yield word
            time.sleep(0.15)

    session, events, assistant = make(handler=long_answer)
    assistant.llm = CancellableLLM()
    assert not session.stop()                                # nothing to stop yet
    assert session.send_text("count")
    wait_for(events, "delta")
    assert session.stop()
    wait_for(events, "assistant_done")
    assert assistant.llm.cancels == 1
    done =[e for e in events if e["type"] == "assistant_done"][-1]
    assert done["status"] == "stopped"
    assert len([e for e in events if e["type"] == "delta"]) < 4
    settle(session)
    assert session.send_text("again")                        # the window is free again


def test_a_stop_pressed_while_the_reply_starts_is_not_forgotten():
    """Found in review: the flag was reset on the worker, after the stop button was already live."""
    events = []

    def slow_page(event):
        if event["type"] == "user":
            time.sleep(0.2)              # the worker is still telling the page about the question
        events.append(event)

    def honest_answer(transcript):       # like the model: a stop before it starts means no reply
        if not llm.cancelled.is_set():
            yield "a whole reply"

    llm = CancellableLLM()
    assistant = Assistant(llm=llm, handler=honest_answer, controller=FakeController())
    session = Session(slow_page, build=lambda: assistant)
    session.start().join(2)
    assert session.send_text("hello")
    assert session.stop()
    wait_for(events, "assistant_done")
    assert [e for e in events if e["type"] == "assistant_done"][-1]["status"] == "stopped"
    assert not [e for e in events if e["type"] == "delta"]
    assert not llm.cancelled.is_set()    # forgotten once the turn ended: the next one is not stopped


def test_the_page_hears_which_tool_the_reply_is_using():
    session, events, assistant = make()
    session._on_tool("read_file", {"file_path": r"C:\Users\u\Documents\report.pdf"})
    session._on_tool("search_web", {"query": "Python 3.14 release date"})
    session._on_tool("get_system_stats", {})
    activity = [(e["tool"], e["detail"]) for e in events if e["type"] == "activity"]
    assert activity == [("read_file", "report.pdf"), ("search_web", "Python 3.14 release date"),
                        ("get_system_stats", "")]


def test_the_session_connects_the_tool_reports_once_the_model_is_loaded():
    events = []
    llm = CancellableLLM()
    assistant = Assistant(llm=llm, handler=answer, controller=FakeController())
    Session(events.append, build=lambda: assistant).start().join(2)
    assert llm.on_tool is not None


def test_links_in_a_reply_open_in_the_browser_only_when_they_are_web_addresses():
    from ui.app import open_in_browser

    opened = []
    for url in ["https://docs.python.org/3/", "http://example.com/a?b=1"]:
        open_in_browser(url, lambda u: opened.append(u) or True)
    for url in ["file:///C:/Windows/System32/cmd.exe", "javascript:alert(1)", "ftp://x.org", "https://", "", None]:
        assert open_in_browser(url, lambda u: opened.append(u) or True) is False
    assert opened == ["https://docs.python.org/3/", "http://example.com/a?b=1"]


def test_the_chats_folder_opens_in_the_file_manager_of_each_system():
    from ui.app import show_folder

    ran = []
    assert show_folder("/home/u/.local/share/halcyon", "linux", ran.append)
    assert show_folder("/Users/u/halcyon", "darwin", ran.append)
    assert ran == [["xdg-open", "/home/u/.local/share/halcyon"], ["open", "/Users/u/halcyon"]]

    def missing(command):
        raise FileNotFoundError(command[0])

    assert show_folder("/srv/halcyon", "linux", missing) is False     # no file manager installed


def drop(*paths):
    """A drop event as pywebview hands it over: the names, and the full paths it found."""
    return {"type": "drop", "dataTransfer": {"files": [
        {"name": pathlib.Path(path).name, **({"pywebviewFullPath": str(path)} if path else {})} for path in paths]}}


def test_a_dropped_file_comes_with_its_full_path_size_and_kind(tmp_path):
    from ui.app import dropped_files

    (tmp_path / "rapor.pdf").write_bytes(b"x" * 2048)
    (tmp_path / "proje").mkdir()
    files = dropped_files(drop(tmp_path / "rapor.pdf", tmp_path / "proje", tmp_path / "rapor.pdf"))
    assert files == [
        {"path": str(tmp_path / "rapor.pdf"), "name": "rapor.pdf", "folder": False, "size": 2048},
        {"path": str(tmp_path / "proje"), "name": "proje", "folder": True, "size": 0},
    ]                                                      # the same file twice is attached once


def test_what_cannot_be_found_is_left_out_and_the_page_gets_the_rest(tmp_path):
    from ui.app import dropped_files

    for i in range(12):
        (tmp_path / f"{i}.txt").write_text("x")
    assert dropped_files(drop(tmp_path / "gone.txt", "")) == []           # no path, or not there
    # All twelve: only the page knows which are attached already, so it applies the limit.
    twelve = drop(*(tmp_path / f"{i}.txt" for i in range(12)))
    assert len(dropped_files(twelve)) == 12
    assert len(dropped_files(twelve, checked=5)) == 5                     # but never without end
    assert dropped_files({}) == [] and dropped_files({"dataTransfer": None}) == []


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Windows has no named pipes in folders")
def test_a_named_pipe_is_neither_attached_nor_read(tmp_path):
    from core.files import read_window, search
    from ui.app import dropped_files

    os.mkfifo(tmp_path / "pipe.txt")
    assert dropped_files(drop(tmp_path / "pipe.txt")) == []
    assert "not a regular file" in read_window(tmp_path / "pipe.txt")     # returns at all
    search("anything", tmp_path)


def test_a_message_can_be_only_files_but_not_nothing():
    seen = []

    def remember(transcript):
        seen.append((transcript.text, transcript.files, transcript.language))
        yield "ok"

    session, events, _ = make(remember)
    assert not session.send_text("  ", [])
    assert not session.send_text("", "C:/not a list.txt")
    assert session.send_text("", ["C:/a.txt", "C:/a.txt", 5, ""] + [f"C:/{i}.txt" for i in range(20)], "tr")
    wait_for(events, "assistant_done")
    text, files, language = seen[0]
    assert (text, language, len(files)) == ("", "tr", 10)
    assert files[:2] == ("C:/a.txt", "C:/0.txt")


def test_drops_are_watched_once_and_become_attach_events(tmp_path, monkeypatch):
    import sys
    import types

    from ui.app import watch_drops

    class Handler:
        def __init__(self, callback, prevent_default=False):
            self.callback, self.prevent_default = callback, prevent_default

    class Events:
        def __init__(self):
            self.handlers = {}

        def __getattr__(self, name):
            return Slot(self.handlers, name)

        def __setattr__(self, name, value):
            if name == "handlers":
                object.__setattr__(self, name, value)

    class Slot:
        def __init__(self, handlers, name):
            self.handlers, self.name = handlers, name

        def __iadd__(self, handler):
            self.handlers.setdefault(self.name, []).append(handler)
            return self

    dom = types.ModuleType("webview.dom")
    dom.DOMEventHandler = Handler
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setitem(sys.modules, "webview.dom", dom)
    events = Events()
    window = types.SimpleNamespace(dom=types.SimpleNamespace(document=types.SimpleNamespace(events=events)))
    emitted = []
    watch_drops(window, emitted.append)
    watch_drops(window, emitted.append)                    # a second "loaded" adds nothing
    # One listener, which prevents nothing: the page stops the web view from opening a file, and
    # dragged text must still land in the message box.
    assert list(events.handlers) == ["drop"] and len(events.handlers["drop"]) == 1
    assert not events.handlers["drop"][0].prevent_default
    events.handlers["drop"][0].callback(drop())                        # dragged text: no files
    assert emitted == []
    events.handlers["drop"][0].callback(drop(tmp_path / "gone.txt"))   # a file, but not there: said
    assert emitted == [{"type": "attach", "files": []}]
    emitted.clear()
    (tmp_path / "a.txt").write_text("hi")
    events.handlers["drop"][0].callback(drop(tmp_path / "a.txt"))
    assert emitted == [{"type": "attach", "files": [
        {"path": str(tmp_path / "a.txt"), "name": "a.txt", "folder": False, "size": 2}]}]


# ---------------------------------------------------------------------- mode

class ModesLLM(FakeLLM):
    def __init__(self):
        self.profile = type("Profile", (), {"llm_model": "small:9b"})()


class ModesController(FakeController):
    """Two modes; deep one runs another model, and entering it waits for `gate`."""

    def __init__(self, llm, works=True):
        super().__init__()
        self.llm, self.works, self.gate, self.pending = llm, works, threading.Event(), None
        self.modes = {"general": self._mode("general"), "deep": self._mode("deep")}

    @staticmethod
    def _mode(key):
        return type("Mode", (), {"key": key})()

    def choices(self):
        return [{"key": key} for key in self.modes]

    def choose(self, key):
        self.gate.wait(5)
        if self.works is None:
            raise RuntimeError("the server went away")
        if self.works:
            self.current = self.modes[key]
            self.llm.profile.llm_model = "large:26b"
        return self.works


def with_modes(works=True, handler=answer):
    events, llm = [], ModesLLM()
    controller = ModesController(llm, works)
    assistant = Assistant(llm=llm, handler=handler, controller=controller, make_voice_loop=lambda handler, ev: None,
                          describe={"model": "small:9b", "hardware": "fake GPU"})
    session = Session(events.append, build=lambda: assistant)
    session.start().join(2)
    return session, events, controller


def test_a_mode_is_chosen_in_the_background_and_owns_the_model_meanwhile():
    session, events, controller = with_modes()
    assert [m["key"] for m in session.modes()] == ["general", "deep"]
    start = len(events)
    assert session.set_mode("deep")
    assert not session.set_mode("deep") and not session.send_text("hi")
    assert not session.mic_on() and not session.new_chat()
    controller.gate.set()
    settle(session)
    wait_for(events[start:] and events, "info", count=2)
    deadline = time.time() + 3
    while events[-1]["type"] != "state" and time.time() < deadline:
        time.sleep(0.01)
    assert events[start:] == [
        {"type": "state", "state": "loading", "detail": "Changing the mode", "mode": "deep"},
        {"type": "info", "model": "large:26b", "hardware": "fake GPU", "mode": "deep"},      # the model that runs now
        {"type": "state", "state": "ready"}]
    assert session.send_text("hi")


@pytest.mark.parametrize("works", [False, None])
def test_a_mode_that_cannot_be_entered_is_said_and_the_window_goes_on(works):
    session, events, controller = with_modes(works)
    controller.gate.set()
    assert session.set_mode("deep")
    wait_for(events, "state", count=4)
    assert events[-3:] == [{"type": "info", "model": "small:9b", "hardware": "fake GPU", "mode": "general"},
                           {"type": "mode_failed", "mode": "deep"}, {"type": "state", "state": "ready"}]
    assert session.send_text("hi")


def test_choosing_the_mode_that_was_offered_says_yes_to_the_offer():
    heard = []

    def handler(transcript):
        heard.append(transcript.text)
        yield "ok"

    session, _, controller = with_modes(handler=handler)
    for prompt, yes in (("Bana sıfırdan bir oyun yaz", "evet"), ("Write me a game from scratch", "yes")):
        controller.pending = type("Offer", (), {"mode": controller.modes["deep"], "prompt": prompt})()
        assert session.set_mode("deep")
        settle(session)
        assert heard[-1] == yes


def test_a_turn_that_changes_the_mode_names_the_model_that_runs_now():
    def handler(transcript):
        if "deep" in transcript.text:
            controller.current = controller.modes["deep"]
            controller.llm.profile.llm_model = "large:26b"
        yield "ok"

    session, events, controller = with_modes(handler=handler)
    for text, infos in (("hello", 1), ("switch to deep mode", 2), ("hello", 2)):
        assert session.send_text(text)
        settle(session)
        assert sum(e["type"] == "info" for e in events) == infos
    assert [e for e in events if e["type"] == "info"][-1]["model"] == "large:26b"


def test_there_is_no_mode_to_choose_before_the_model_has_loaded():
    session = Session(lambda event: None, build=lambda: None)
    assert session.modes() == [] and not session.set_mode("deep")
    assert Bridge().modes() == [] and Bridge().set_mode("deep") is False
    loaded, _, _ = make()
    assert not loaded.set_mode("deep")             # a controller without modes
