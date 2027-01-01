"""
What the window talks to: one conversation with the assistant, as a stream of events.

The window (ui/app.py) knows nothing about models, microphones or tools. It calls three things
here - send a typed message, turn the microphone on, turn it off - and draws the events that
come back. Every event is a small dict that becomes JSON for the page:

    {"type": "state", "state": "loading" | "ready" | "listening" | "transcribing" | "thinking"
                                | "speaking" | "error", "detail": "...",
                       "mode": "deep"}        (with "loading", when it is a change of mode)
    {"type": "user", "text": "...", "via": "text" | "voice", "files": ["C:/full/path.pdf"]}
                                              (files only when some were attached)
    {"type": "assistant_start"}
    {"type": "delta", "text": "..."}          (the reply as it is generated)
    {"type": "assistant_done", "status": "mode: general | ..."}
    {"type": "info", "model": "...", "hardware": "...", "mode": "general"}   (also after either changes)
    {"type": "mode_failed", "mode": "deep"}   (it could not be entered; the mode before it stays)
    {"type": "mic", "on": true | false}       (the microphone really is on or off now)
    {"type": "awake", "awake": true | false}  (false: only "Hey Halcyon" is listened for)
    {"type": "error", "message": "..."}
    {"type": "start_failed", "reason": "ollama_missing" | "ollama_silent" | "model_missing" | "other",
                             "detail": "...", "model": "..."}   (nothing works until retry() does)
    {"type": "projects", "projects": [{"id", "name", "folder", "instructions"}], "current": 3}
                                              (current: the project new chats go into, or null)
    {"type": "connections", "servers": [{"name", "state", "problem", "tools", "left_out", "shortened"}]}   (core/mcp.py)
    {"type": "activity", "tool": "read_file", "detail": "report.pdf"}   (a tool the reply is using)

The work happens on background threads, so the window never freezes while a model loads or a
reply is written. Pure Python with no window code, so it is tested without one
(tests/test_ui_session.py); the model, the handler and the voice loop are injected.

The microphone is opened only when the user presses the button: nothing here opens it by itself.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from core import attachments
from core.approval import ANSWER_SECONDS

Emit = Callable[[dict], None]

# Voice loop states, as the page names them (voice.pipeline.State is mapped by name).
VOICE_STATES = {"IDLE": "ready", "LISTENING": "listening", "TRANSCRIBING": "transcribing",
                "RESPONDING": "thinking", "SPEAKING": "speaking"}


@dataclass
class Assistant:
    """What a session needs, built once: the model client, the handler that answers, and the rest."""

    llm: Any                                  # core.llm.SpeechLLM
    handler: Callable[[Any], Iterator[str]]   # transcript -> text deltas (ModeController.handler)
    controller: Any = None                    # core.router.ModeController, or None
    profile: Any = None
    hardware: Any = None
    make_voice_loop: Callable[[Any, Any], Any] | None = None   # (handler, events) -> VoiceLoop
    describe: dict = field(default_factory=dict)
    close: Callable[[], None] | None = None   # what was started for it ends with the window


def build_assistant(confirmed: bool = False, memory: Any = None) -> Assistant:  # noqa: ANN401 - core.memory.Memory
    """
    The real assistant, built the way `python -m voice.cli --llm` builds it, except that the model
    is chosen for typing first: Whisper loads only when the microphone is pressed, so the window
    takes a larger language model with the small Whisper over a smaller one with the large
    Whisper, and uses the large Whisper anyway when it fits at that moment (core/vram.py).
    """
    import config
    from core.ollama_server import OllamaServer

    server = OllamaServer(config.OLLAMA_BASE_URL)
    server.ensure()
    try:
        return _build_on(server, confirmed, memory)
    except BaseException:
        server.close()
        raise


def _build_on(server: Any, confirmed: bool, memory: Any) -> Assistant:  # noqa: ANN401 - core.ollama_server.OllamaServer
    from dataclasses import replace

    from core.fit import fit_to_gpu
    from core.hardware import detect
    from core.llm import check_model_available, installed_models
    from core.ollama_server import NO_MODEL, StartProblem
    from core.profiles import apply_to_voice_settings, resolve
    from core.voice_tools import get_voice_tools
    from core.vram import (LLM_GIB, TYPING_LADDER, ollama_resident_gib, query_free_vram_gib, speech_model_now,
                           unload_split_models)
    from voice.cli import make_llm_handler
    from voice.settings import DEFAULT

    unload_split_models()
    hardware = detect()
    installed = installed_models()
    profile = resolve(hardware, None, installed=installed, typing=True)
    available, problem = check_model_available(profile)
    if not available:
        raise StartProblem(NO_MODEL, problem, model=profile.llm_model)
    tools = get_voice_tools(confirmed=confirmed)
    if memory is not None:
        from core.memory import memory_tools

        tools += memory_tools(memory)
    llm, handler, controller = make_llm_handler(profile, tools, modes=True,
                                                spoken=False,
                                                hardware=hardware, installed=installed)
    if memory is not None:
        llm.facts = memory.statement
    profile = fit_to_gpu(llm, profile, installed, ladder=TYPING_LADDER)
    if controller is not None:
        controller.rebase()
    describe = {"model": profile.llm_model, "hardware": hardware.gpu_name or "no GPU"}

    def make_voice_loop(voice_handler: Any, events: Any) -> Any:  # noqa: ANN401
        from voice.pipeline import VoiceLoop

        speech = profile.stt_model
        if profile.stt_device == "cuda":
            measured = query_free_vram_gib()
            running = llm.profile          # the mode's model, which may be the deep one
            need = LLM_GIB.get(running.llm_model, {}).get(running.llm_num_ctx)
            speech = speech_model_now(profile.stt_model, measured[0] if measured else None,
                                      llm_need_gib=need, resident_gib=ollama_resident_gib())
        describe["speech"] = speech
        settings = apply_to_voice_settings(replace(profile, stt_model=speech), DEFAULT, hardware)
        return VoiceLoop(voice_handler, settings, events)

    return Assistant(llm=llm, handler=handler, controller=controller, profile=profile, hardware=hardware,
                     make_voice_loop=make_voice_loop, describe=describe, close=server.close)


class Session:
    # How long a question about a change waits for the user before it counts as a no.
    answer_seconds = ANSWER_SECONDS

    def __init__(self, emit: Emit, build: Callable[[], Assistant] = build_assistant,
                 history: Any = None, audit: Any = None,  # noqa: ANN401 - ui.history.History / core.approval.AuditLog
                 memory: Any = None,  # noqa: ANN401 - core.memory.Memory, the one `build` was given
                 connections: Any = None) -> None:  # noqa: ANN401 - core.mcp.Connections
        self._out = emit
        self.connected = connections
        self.memory = memory
        # With an audit log the session answers the file tools' questions (core/approval.py):
        # build the assistant with get_voice_tools(confirmed=True) only then.
        self.audit = audit
        self.approvals: Any = None
        self._questions: dict[int, tuple[threading.Event, list[str]]] = {}
        self._mic_closing = False      # the microphone was turned off; its turn may still be running
        self._closed = False           # the window was closed: nothing may start any more
        self._build = build
        self.assistant: Assistant | None = None
        self._lock = threading.Lock()
        self._loading = False          # the assistant is being built
        self._busy = False             # a typed reply owns the model
        self._voice = None             # the running voice loop, which owns the model while it runs
        self._speaker = "male"         # which of the two voices replies are read in
        self._wake_word = (False, None) # answer only after "Hey Halcyon", and the window's language
        self._mic_starting = False     # a voice loop is being built (owns the model already)
        self._voice_thread: threading.Thread | None = None

        self._attached: list[str] = []      # files on the page for the next message: a spoken one too
        self._turn_files: tuple[str, ...] = ()   # what the spoken turn being answered was given

        self.history = history
        self.chat_id: int | None = None     # the saved chat on screen; None until its first message
        self.project: dict | None = None    # the project of the chat on screen, or of the next one
        self._reply: list[str] = []         # the reply being written, to be saved when it is done
        self._reply_via = "text"
        self._reply_failed = False          # an error arrived while the reply was being written
        self._restore: list[dict] | None = None   # a reopened chat, for a model still loading
        self._stopping = False              # the stop button was pressed during this reply
        self._told: dict = {}               # the model and mode the page was last told

    # ---------------------------------------------------------------- events

    def emit(self, event: dict) -> None:
        """Send an event to the page, and keep what it shows of the conversation."""
        self._out(event)
        if self.history is None:
            return
        try:
            self._record(event)
        except Exception as exc:  # noqa: BLE001 - a full disk must not end the conversation
            self._out({"type": "error", "message": f"The conversation could not be saved: {exc}"})

    def _record(self, event: dict) -> None:
        kind = event["type"]
        if kind == "user":
            if self.chat_id is None or not self.history.exists(self.chat_id):
                # Named after what was typed, or the first file: never after the generated request.
                self.chat_id = self.history.create(event["text"] or attachments.name_of(event["files"][0]),
                                                   self._project_id())
                self._out({"type": "chat", "id": self.chat_id})
            self._reply, self._reply_via, self._reply_failed = [], event.get("via", "text"), False
            self.history.add(self.chat_id, "user", event["text"], self._reply_via, files=event.get("files"))
            self._send_chats()
        elif kind == "assistant_start":
            self._reply, self._reply_failed = [], False
        elif kind == "delta":
            self._reply.append(event["text"])
        elif kind == "error":
            self._reply_failed = bool(self._reply)
        elif kind == "assistant_done":
            text, self._reply = "".join(self._reply).strip(), []
            if text and self.chat_id is not None:
                # A reply an error cut short is kept, marked, so it is not shown or given back to
                # the model as a finished answer (found in review).
                status = ("error" if self._reply_failed
                          else event.get("status") if event.get("status") in ("interrupted", "stopped")
                          else "")
                self.history.add(self.chat_id, "assistant", text, self._reply_via, status)
                self._send_chats()

    def _send_chats(self) -> None:
        if self.history is not None:
            self._out({"type": "chats", "chats": self.history.chats()})

    # ----------------------------------------------------------------- start

    def start(self) -> threading.Thread:
        """Load the model in the background; the page shows 'loading' until 'ready'."""
        self._loading = True
        thread = threading.Thread(target=self._load, name="halcyon-ui-load", daemon=True)
        thread.start()
        return thread

    def retry(self) -> bool:
        """Try to start again after `start_failed`. False when it is running or being tried already."""
        with self._lock:
            if self.assistant is not None or self._loading or self._closed:
                return False
            self._loading = True
        self.start()
        return True

    def _load(self) -> None:
        self.emit({"type": "state", "state": "loading", "detail": "Loading the model"})
        self._send_projects()
        self._send_chats()             # the saved chats can be read while the model loads
        try:
            assistant = self._build()
        except Exception as exc:  # noqa: BLE001 - shown in the window, not a crash
            self._loading = False      # before the page is told, so its button works at once
            self.emit({"type": "state", "state": "error", "detail": str(exc)})
            self.emit({"type": "start_failed", "reason": getattr(exc, "reason", "other"), "detail": str(exc),
                       "model": getattr(exc, "model", "")})
            return
        with self._lock:
            closed = self._closed
            if not closed:
                self.assistant = assistant
                self._apply_restore()      # a chat reopened while the model was loading
        if closed:                         # the window was closed while the model loaded
            if assistant.close is not None:
                assistant.close()
            return
        if self.history is not None:
            from core import project

            assistant.llm.project = lambda: project.statement(self.project)
        if hasattr(assistant.llm, "on_tool"):
            assistant.llm.on_tool = self._on_tool
        if self.audit is not None:
            import config
            from core.approval import Approvals

            # The page hears the recorded answer and the tool's result from the broker, and
            # Halcyon's own folder (the chats, this log) is never a target (found in review).
            self.approvals = Approvals(self._ask, self.audit, tell=self.emit,
                                       protected=(self.audit.path.parent,))
            config.set_approval_callback(self.approvals)
            # A running command ends when the reply is stopped, the microphone of its spoken turn
            # is turned off, or the window closes (core/commands.py; found in review).
            config.set_cancel_check(lambda: bool(
                self._stopping or self._cancelled() or self._closed
                or (self._mic_closing and self._voice is not None)))
            if hasattr(assistant.llm, "on_tool_done"):
                assistant.llm.on_tool_done = self.approvals.note_result
            if self.connected is not None:
                # Only with the cards: every call of a connected program's tool asks (core/mcp.py).
                self.connected.changed = self._send_connections
                assistant.llm.connected = self.connected
                self.connected.start()
        self._tell_info(history=self.history is not None)
        self.emit({"type": "state", "state": "ready"})

    # ------------------------------------------------------------------ text

    def send_text(self, text: str, files: list | None = None, language: str = "") -> bool:
        """
        Answer a typed message, with the files attached to it, on a background thread. False (and
        nothing happens) when there is neither text nor a file, the model is not loaded yet, or a
        reply is still being written.
        """
        text = (text or "").strip()
        files = attachments.clean(files)
        if not (text or files) or self.assistant is None:
            return False
        with self._lock:
            # While the microphone is on, the voice loop owns the model: one conversation at a time.
            if self._busy or self._voice is not None or self._mic_starting:
                return False
            self._busy = True
            # Reset here, with the turn claimed: reset on the worker it erased a stop pressed
            # while the turn was starting (found in review).
            self._stopping = False
        threading.Thread(target=self._answer_text, args=(text, files, language), name="halcyon-ui-text", daemon=True).start()
        return True

    def _answer_text(self, text: str, files: list[str], language: str) -> None:
        from voice.language import guess_language
        from voice.stt import Transcript

        try:
            self._typed(True)
            self.emit({"type": "user", "text": text, "via": "text", **({"files": files} if files else {})})
            self.emit({"type": "state", "state": "thinking"})
            self.emit({"type": "assistant_start"})
            # The window's language when the words do not tell: "Tezimin konusunu unut." has no
            # Turkish letter, and was answered in English.
            spoken_in = guess_language(text, fallback="tr" if language == "tr" else "en")
            transcript = Transcript(text=text, language=spoken_in, language_probability=1.0,
                                    duration_ms=0, latency_ms=0, files=tuple(files))
            for delta in self.assistant.handler(transcript):
                # Read to its end even after a stop: the model ends the reply itself within a
                # moment, and records what was shown (breaking out could lose it, found in review).
                if delta and not self._stopping:
                    self.emit({"type": "delta", "text": delta})
            self.emit({"type": "assistant_done", "status": "stopped" if self._stopping else self._status()})
            self._tell_changes()
        except Exception as exc:  # noqa: BLE001
            self.emit({"type": "error", "message": str(exc)})
            self.emit({"type": "assistant_done", "status": ""})
        finally:
            with self._lock:
                self._busy = False
                # A stop pressed as the reply ended must not stop the next one, typed or spoken.
                self._clear_cancel()
            self.emit({"type": "state", "state": "listening" if self._voice is not None else "ready"})

    def _clear_cancel(self) -> None:
        clear = getattr(self.assistant.llm, "clear_cancel", None) if self.assistant else None
        if clear is not None:
            clear()

    # ------------------------------------------------------------------ mode

    def modes(self) -> list[dict]:
        """The modes to choose from (ModeController.choices); none before the model has loaded."""
        choices = getattr(self.assistant.controller, "choices", None) if self.assistant else None
        return choices() if choices is not None else []

    def set_mode(self, key: str) -> bool:
        """
        Enter a mode the user picked in the window, on a background thread: it may load a model.
        False (and nothing happens) while a reply is written, the microphone is on, or the model
        is loading. Picking the mode Halcyon has just offered is a yes to that offer, so the
        request that was waiting is answered there.
        """
        from voice.language import guess_language

        controller = self.assistant.controller if self.assistant else None
        if key not in getattr(controller, "modes", {}):
            return False
        with self._lock:
            if not self._idle() or self._closed:
                return False
            offer = controller.pending
            accepts = offer is not None and offer.mode.key == key
            if not accepts:
                self._busy = True
                self._stopping = False
        if accepts:
            return self.send_text("evet" if guess_language(offer.prompt) == "tr" else "yes")
        threading.Thread(target=self._change_mode, args=(controller, key), name="halcyon-ui-mode", daemon=True).start()
        return True

    def _change_mode(self, controller: Any, key: str) -> None:  # noqa: ANN401
        self.emit({"type": "state", "state": "loading", "detail": "Changing the mode", "mode": key})
        try:
            entered = controller.choose(key)
        except Exception:  # noqa: BLE001 - said in the window, not a crash
            entered = False
        with self._lock:
            self._busy = False
            self._clear_cancel()
        self._tell_info()
        if not entered:
            self.emit({"type": "mode_failed", "mode": key})
        self.emit({"type": "state", "state": "ready"})

    # ----------------------------------------------------------------- voice

    def mic_on(self) -> bool:
        """Start listening (the user pressed the button). False if it is already on or not ready."""
        assistant = self.assistant
        if assistant is None or assistant.make_voice_loop is None:
            return False
        with self._lock:
            # Reserved before the loop is built, so a second request, or a typed reply, cannot
            # slip in between the check and the start (found in review).
            if self._busy or self._voice is not None or self._mic_starting:
                return False
            self._mic_starting = True
            self._mic_closing = False
        from voice.pipeline import VoiceEvents

        def state(value: Any) -> None:  # noqa: ANN401
            self.emit({"type": "state", "state": VOICE_STATES.get(getattr(value, "name", str(value)), "ready")})

        def user(transcript: Any) -> None:  # noqa: ANN401
            self._typed(False)
            # Files dropped on the window go with the next message, said or typed (found in a live
            # test: "the file I gave you" was asked out loud, and the model had never seen it).
            with self._lock:
                self._turn_files, self._attached = tuple(self._attached), []
            files = list(self._turn_files)
            self.emit({"type": "user", "text": transcript.text, "via": "voice", **({"files": files} if files else {})})
            self.emit({"type": "assistant_start"})

        def speech_start() -> None:
            # The GPU idles down between turns; waking it while the user is still talking hides
            # the ~2 s it takes, as the terminal loop does (found in review).
            prewarm = getattr(assistant.llm, "prewarm", None)
            if prewarm is not None:
                prewarm()

        def done(_text: str) -> None:
            self.emit({"type": "assistant_done", "status": self._status()})
            self._tell_changes()

        events = VoiceEvents(
            on_state=state,
            on_speech_start=speech_start,
            on_user=user,
            on_response_delta=lambda delta: self.emit({"type": "delta", "text": delta}),
            on_response_done=done,
            on_awake=lambda awake: self.emit({"type": "awake", "awake": awake}),
            on_barge_in=lambda: self.emit({"type": "assistant_done", "status": "interrupted"}),
            on_error=lambda exc: self.emit({"type": "error", "message": str(exc)}),
        )
        try:
            loop = assistant.make_voice_loop(self._voice_handler, events)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._mic_starting = False
            self.emit({"type": "error", "message": f"The microphone could not start: {exc}"})
            self.emit({"type": "mic", "on": False})
            return False
        with self._lock:
            self._voice, self._mic_starting = loop, False
            loop.wake_word, loop.called_in = self._wake_word
            loop.speaker = self._speaker
        self.emit({"type": "mic", "on": True})
        if "speech" in assistant.describe:       # which Whisper the microphone got, for the page
            self._tell_info()
        self.emit({"type": "state", "state": "loading", "detail": "Loading the speech models"})
        self._voice_thread = threading.Thread(target=self._run_voice, args=(loop,), name="halcyon-ui-voice",
                                              daemon=True)
        self._voice_thread.start()
        return True

    def _run_voice(self, loop: Any) -> None:  # noqa: ANN401
        try:
            loop.run()
        except Exception as exc:  # noqa: BLE001
            self.emit({"type": "error", "message": f"The microphone stopped: {exc}"})
        finally:
            try:
                loop.close()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                if self._voice is loop:       # only the loop this worker ran
                    self._voice = None
            # Said whether it was turned off or stopped by an error, so the page never stays
            # in its microphone-on state with the message box off (found in review).
            self.emit({"type": "mic", "on": False})
            self.emit({"type": "state", "state": "ready"})

    def _voice_handler(self, transcript: Any) -> Iterator[str]:  # noqa: ANN401 - voice.stt.Transcript
        from dataclasses import replace

        files, self._turn_files = self._turn_files, ()
        if files:
            transcript = replace(transcript, files=files)
        return self.assistant.handler(transcript)

    def set_attached(self, files: list | None) -> bool:
        """The files on the page waiting for the next message, so a spoken one gets them too."""
        with self._lock:
            self._attached = attachments.clean(files)
        return True

    def set_wake_word(self, on: bool, language: str = "") -> bool:
        """Answer speech only after "Hey Halcyon" (voice/wake.py): from now on, and whenever the microphone is on."""
        with self._lock:
            self._wake_word = (bool(on), language if language in ("tr", "en") else None)
            if self._voice is not None:
                self._voice.wake_word, self._voice.called_in = self._wake_word
        return True

    def set_voice(self, speaker: str) -> bool:
        """The voice of the replies, from the next sentence on, and whenever the microphone is on."""
        if speaker not in ("male", "female"):
            return False
        with self._lock:
            self._speaker = speaker
            if self._voice is not None:
                self._voice.speaker = speaker
        return True

    def mic_off(self) -> bool:
        with self._lock:
            loop = self._voice
            if loop is not None:
                # A spoken turn waiting on a question ends with a no: the loop waits for that turn
                # before it lets go of the microphone, so waiting for the loop would never end.
                self._mic_closing = True
        if loop is None:
            return False
        loop.stop()
        return True

    def close(self) -> None:
        """The window is closing: a running command ends with everything it started before Halcyon exits."""
        from core import commands

        with self._lock:
            self._closed = True
            assistant = self.assistant
        self.mic_off()
        commands.stop_all()
        if self.connected is not None:
            self.connected.close()
        if assistant is not None and assistant.close is not None:
            assistant.close()

    def stop(self) -> bool:
        """
        The stop button: end the typed reply being written, or a spoken turn waiting on a question.
        What was written stays, marked as stopped. False when there is nothing to stop.
        """
        from core import commands

        with self._lock:
            if not self._busy:
                if self._voice is not None and (self._questions or commands.running()):
                    # A spoken turn waiting on a question, or running the command it allowed: the
                    # stop button ends it as it ends a typed reply (found in review).
                    commands.stop_running()
                    cancel = getattr(self.assistant.llm, "cancel", None) if self.assistant else None
                    if cancel is not None:
                        cancel()
                    return True
                return False
            self._stopping = True
            # Under the lock, so it cannot land after the turn ended and stop the next one.
            cancel = getattr(self.assistant.llm, "cancel", None) if self.assistant else None
            if cancel is not None:
                cancel()
        return True

    # Which argument says what a tool is working on, shown as "reading report.pdf".
    _TOOL_DETAIL = ("file_path", "directory_path", "path", "query", "url", "text")

    def _on_tool(self, name: str, arguments: dict) -> None:
        if self.approvals is not None:
            self.approvals.note_call(name, arguments)
        detail = ""
        if self.connected is not None and name.startswith("mcp_"):
            detail, arguments = name[4:].replace("_", " "), {}       # the program's name and its tool's
        for key in self._TOOL_DETAIL:
            value = str(arguments.get(key) or "").strip()
            if value:
                if key.endswith("path"):
                    value = value.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or value
                detail = value if len(value) <= 60 else value[:57] + "..."
                break
        self.emit({"type": "activity", "tool": name, "detail": detail})

    # ------------------------------------------------------------- questions

    def _ask(self, request: dict) -> str:
        """
        Show a question about a change (core/approval.py) and wait for the user's answer. Runs on
        the reply's thread, which waits here. The stop button, or the microphone turned off during
        a spoken turn, ends the wait with a no; so does silence for `answer_seconds`.
        """
        from core.approval import ALWAYS, NO, NO_ANSWER, STOPPED, YES

        number = request["id"]
        waiter, box = threading.Event(), []
        with self._lock:
            if self._stopping:
                return STOPPED
            spoken = not self._busy
            self._questions[number] = (waiter, box, time.monotonic() + self.answer_seconds)
        loop = self._voice if spoken else None
        listen = getattr(loop, "listen", None)
        from core.approval import SCREEN_ONLY

        # "spoken": the card can be answered out loud. A command is announced, never listened for,
        # so its card does not invite a spoken answer (found in review).
        self.emit({"type": "confirm", **request,
                   "spoken": listen is not None and request["operation"] not in SCREEN_ONLY})
        answer, deadline = NO_ANSWER, time.monotonic() + self.answer_seconds

        def ended() -> bool:
            return bool(self._stopping or self._cancelled()
                        or (spoken and (self._voice is None or self._mic_closing)))

        prompt = ""
        if listen is not None:
            from core.approval import SCREEN_ONLY, spoken_question
            prompt = spoken_question(request, getattr(loop, "language", None))
            if request["operation"] in SCREEN_ONLY:
                # Said once, and not listened for: only a click answers it.
                say = getattr(loop, "say", None)
                if say is not None:
                    say(prompt)
                listen = None
        request["via"] = "screen"
        while time.monotonic() < deadline:
            if listen is not None and not waiter.is_set() and not ended():
                # A spoken turn: read the question out and listen for the answer. A click on the
                # card still counts, and ends the listening.
                heard = listen(prompt, until=lambda: waiter.is_set() or ended(),
                               timeout=max(0.0, deadline - time.monotonic()))
                if heard is not None and not waiter.is_set():
                    from core.approval import spoken_answer, spoken_retry
                    said = spoken_answer(heard.text)
                    self.emit({"type": "confirm_heard", "id": number, "text": heard.text})
                    if said is not None and not waiter.is_set():
                        if ended():
                            answer = STOPPED
                            break
                        request.update(via="voice", heard=heard.text)
                        answer = said
                        break
                    prompt = spoken_retry(getattr(loop, "language", None))
                    continue
            if waiter.wait(0.05):
                # A stop wins over an Allow that arrives with it (found in review).
                answer = STOPPED if ended() else (box[0] if box and box[0] in (YES, ALWAYS) else NO)
                break
            if ended():
                answer = STOPPED
                break
        with self._lock:
            self._questions.pop(number, None)
        # The broker records the answer and then tells the page (confirm_done).
        return answer

    def _cancelled(self) -> bool:
        """The reply was stopped from elsewhere (a barge-in, the stop button) while a question waited."""
        flag = getattr(self.assistant.llm, "_cancel", None) if self.assistant else None
        return bool(flag is not None and flag.is_set())

    def answer(self, number: int, yes: bool, always: bool = False) -> bool:
        """
        The user's answer to a question on the screen. False when it is no longer waiting. `always`:
        the same kind of change is not asked about again in this chat (core/approval.py CHAT_ALLOWED).
        """
        from core.approval import ALWAYS, NO, YES

        with self._lock:
            waiting = self._questions.get(int(number))
            if waiting is None or self._stopping or self._cancelled():
                return False
            waiter, box, deadline = waiting
            if box or time.monotonic() >= deadline:
                return False              # answered already, or too late to count
            box.append((ALWAYS if always is True else YES) if yes is True else NO)
        waiter.set()
        return True

    # ----------------------------------------------------------------- chats

    def chats(self) -> list[dict]:
        return self.history.chats() if self.history is not None else []

    def _idle(self) -> bool:
        """Nothing owns the model (call under the lock): a chat can be switched."""
        return not (self._busy or self._voice is not None or self._mic_starting)

    def new_chat(self) -> bool:
        """An empty conversation. False while a reply is written or the microphone is on."""
        with self._lock:
            if not self._idle():
                return False
            self._switch(None, [], self.project)
        return True

    def open_chat(self, chat_id: int) -> bool:
        """Show a saved chat and carry on from it. False while busy, or if it no longer exists."""
        if self.history is None:
            return False
        with self._lock:
            if not self._idle() or not self.history.exists(chat_id):
                return False
            project = self.history.project((self.history.chat(chat_id) or {}).get("project"))
            self._switch(chat_id, self.history.messages(chat_id), project)
        return True

    def search_chats(self, query: str) -> list[dict]:
        return self.history.search(query) if self.history is not None else []

    def delete_all_chats(self) -> bool:
        """Delete every saved chat. Refused while a reply is written or the microphone is on."""
        if self.history is None:
            return False
        with self._lock:
            if not self._idle():
                return False
            self.history.delete_all()
            self._switch(None, [], self.project)
        self._send_chats()
        return True

    def rename_chat(self, chat_id: int, title: str) -> bool:
        if self.history is None or not self.history.rename(chat_id, title):
            return False
        self._send_chats()
        return True

    def pin_chat(self, chat_id: int, pinned: bool) -> bool:
        if self.history is None or not self.history.pin(chat_id, pinned):
            return False
        self._send_chats()
        return True

    def export_chat(self, chat_id: int, language: str = "en") -> tuple[str, str] | None:
        """A saved chat as (file name, Markdown), or None when it no longer exists (ui/export.py)."""
        from ui.export import file_name, to_markdown

        chat = self.history.chat(chat_id) if self.history is not None else None
        if chat is None:
            return None
        return file_name(chat["title"], language), to_markdown(chat, self.history.messages(chat_id), language)

    def delete_chat(self, chat_id: int) -> bool:
        """Delete a saved chat. The one on screen can only go while nothing is being written to it."""
        if self.history is None:
            return False
        with self._lock:
            current = chat_id == self.chat_id
            if current and not self._idle():
                return False
            if not self.history.delete(chat_id):
                return False
            if current:
                self._switch(None, [], self.project)
        self._send_chats()
        return True

    def _switch(self, chat_id: int | None, messages: list[dict], project: dict | None) -> None:
        """(Under the lock.) Put another conversation on screen and in the model's history."""
        self.chat_id = chat_id
        if self.approvals is not None:
            self.approvals.forget_allowed()
        self._use_project(project)
        self._reply = []
        self._restore = messages
        self._apply_restore()
        self._out({"type": "conversation", "id": chat_id, "messages": messages, "project": self._project_id()})

    def _apply_restore(self) -> None:
        """(Under the lock.) Give the model the conversation that was switched to, once it exists."""
        if self._restore is None or self.assistant is None:
            return
        messages, self._restore = self._restore, None
        llm = self.assistant.llm
        if messages and hasattr(llm, "load_history"):
            llm.load_history([{**m, "text": attachments.request(m["text"], m.get("files"))} for m in messages])
        elif hasattr(llm, "reset"):
            llm.reset()
        forget = getattr(self.assistant.controller, "forget", None)
        if forget is not None:
            forget()

    # ---------------------------------------------------- connected programs

    def connections(self) -> dict:
        """The programs whose tools Halcyon may use, and the text of mcp.json, for the settings."""
        if self.connected is None:
            return {"on": False, "text": "", "problem": "", "servers": []}
        return {"on": True, "text": self.connected.text(), "problem": self.connected.problem,
                "servers": self.connected.describe()}

    def _send_connections(self) -> None:
        self._out({"type": "connections", "servers": self.connected.describe()})

    def save_connections(self, text: str) -> dict:
        """Keep a new mcp.json and start its programs. What was wrong with it, when it was refused."""
        from core.mcp import ConfigProblem

        # Not before the assistant is there: only then are the cards that ask.
        if self.connected is None or self.approvals is None:
            return {"ok": False, "problem": "not ready yet"}
        try:
            self.connected.save(text)
        except (ConfigProblem, OSError) as problem:
            return {"ok": False, "problem": str(problem)}
        return {"ok": True, "problem": ""}

    # -------------------------------------------------------------- projects

    def _project_id(self) -> int | None:
        return self.project["id"] if self.project else None

    def _use_project(self, project: dict | None) -> None:
        """(Under the lock.) Where the tools work, and what the model is told, from the next message on."""
        import config

        self.project = project
        config.set_project_folder(project["folder"] if project else None)

    def _send_projects(self) -> None:
        if self.history is not None:
            self._out({"type": "projects", "projects": self.history.projects(), "current": self._project_id()})

    def open_project(self, number: int | None) -> bool:
        """An empty chat in a project, or in none. False while busy, or if it no longer exists."""
        if self.history is None:
            return False
        with self._lock:
            project = self.history.project(number)
            if not self._idle() or (number is not None and project is None):
                return False
            self._switch(None, [], project)
        return True

    def save_project(self, number: int | None, name: str, folder: str, instructions: str) -> dict:
        """Make a project and open it, or change one: {"ok": True, "id": n}, or why not (core/project.py)."""
        from core.project import GONE, ProjectProblem, check

        if self.history is None:
            return {"ok": False, "reason": "failed"}
        with self._lock:
            # A change to the open project moves where its tools work: not in the middle of a reply.
            if (number is None or number == self._project_id()) and not self._idle():
                return {"ok": False, "reason": "busy"}
            try:
                saved = self.history.save_project(number, *check(name, folder, instructions))
            except ProjectProblem as problem:
                return {"ok": False, "reason": problem.reason}
            except Exception:  # noqa: BLE001 - a full disk is said in the dialog, not a crash
                return {"ok": False, "reason": "failed"}
            if saved is None:
                return {"ok": False, "reason": GONE}
            if number is None:
                self._switch(None, [], self.history.project(saved))
            elif number == self._project_id():
                self._use_project(self.history.project(saved))
        self._send_projects()
        return {"ok": True, "id": saved}

    def move_chat(self, chat_id: int, project: int | None) -> bool:
        """
        Put a chat in a project, or in none. The chat on screen takes the window along, so it cannot
        be moved while a reply is written: the tools would change folder under it.
        """
        if self.history is None:
            return False
        with self._lock:
            current = chat_id == self.chat_id
            if (current and not self._idle()) or not self.history.move(chat_id, project):
                return False
            if current:
                self._use_project(self.history.project(project))
        self._send_projects()
        self._send_chats()
        return True

    def delete_project(self, number: int) -> bool:
        """Delete a project: its chats stay, in no project, and its folder is not touched."""
        if self.history is None:
            return False
        with self._lock:
            current = number == self._project_id()
            if (current and not self._idle()) or not self.history.delete_project(number):
                return False
            if current:
                self._use_project(None)
        self._send_projects()
        self._send_chats()
        return True

    # ---------------------------------------------------------------- memory

    # These need no idle moment: the list is read afresh for every message.

    def approval_history(self) -> list[dict]:
        """The latest questions about changes and how they were answered (core/approval.py)."""
        return self.audit.recent() if self.audit is not None else []

    def facts(self) -> list[dict]:
        return self.memory.facts() if self.memory is not None else []

    def add_fact(self, text: str) -> dict:
        """Remember something the user wrote in the settings: {"ok": True}, or why not."""
        from core.memory import FactProblem

        if self.memory is None:
            return {"ok": False, "reason": "off"}
        try:
            self.memory.add(text)
        except FactProblem as problem:
            return {"ok": False, "reason": problem.reason}
        except Exception:  # noqa: BLE001 - a full disk is said in the settings, not a crash
            return {"ok": False, "reason": "failed"}
        return {"ok": True}

    def delete_fact(self, number: int) -> bool:
        return self.memory is not None and self.memory.delete(number)

    def delete_all_facts(self) -> bool:
        if self.memory is None:
            return False
        self.memory.delete_all()
        return True

    # ---------------------------------------------------------------- helpers

    def _typed(self, typed: bool) -> None:
        """A typed turn gets the typed setup (more tool rounds); a spoken one the spoken setup."""
        from core.llm import SPOKEN_TOOL_ROUNDS, TYPED_TOOL_ROUNDS

        assistant = self.assistant
        if assistant is None:
            return
        if hasattr(assistant.llm, "max_tool_rounds"):
            assistant.llm.max_tool_rounds = TYPED_TOOL_ROUNDS if typed else SPOKEN_TOOL_ROUNDS
        if assistant.controller is not None:
            assistant.controller.set_spoken(not typed)

    def _running(self) -> dict:
        """The mode, and the model that runs now: deep mode has its own."""
        profile = getattr(self.assistant.llm, "profile", None)
        model = getattr(profile, "llm_model", None) or self.assistant.describe.get("model", "")
        return {"model": model, "mode": self._mode()}

    def _tell_info(self, **more: Any) -> None:  # noqa: ANN401
        self._told = self._running()
        self.emit({"type": "info", **self.assistant.describe, **self._told, **more})

    def _tell_changes(self) -> None:
        """After a turn that changed the mode by asking, the page names the model that runs now."""
        if self._running() != self._told:
            self._tell_info()

    def _mode(self) -> str:
        controller = self.assistant.controller if self.assistant else None
        return controller.current.key if controller is not None else "general"

    def _status(self) -> str:
        controller = self.assistant.controller if self.assistant else None
        return controller.status() if controller is not None else ""
