"""
Asking before Halcyon changes anything, and keeping a record of what it did.

The file tools that write, append and delete already ask through `tools.get_user_approval`, which
calls a registered callback, or, when none is registered, waits on `input()` in the terminal. In
the window nobody is watching the terminal, so those tools were switched off there. This module is
the callback the window registers:

- the question goes to whoever can answer it (the window shows a card with what will change and
  two buttons), and the tool waits for the answer;
- everything that is not a clear yes is a no: no one to ask, no answer in time, the stop button,
  an error while asking. A file is never changed because a question went unanswered;
- every question, its answer and what the tool then did is appended to an audit log, one JSON
  object per line. If the log cannot be written, the answer is no: an action that cannot be
  recorded is not taken.

Only the window registers it. `python -m voice.cli` (the terminal voice loop) registers nothing
and keeps these tools off, as before.

In a spoken turn the question is also read out, and a spoken answer counts (`spoken_question`,
`spoken_answer`). A misheard sentence must never reach a destructive tool, so a spoken yes counts
only when it is short, plainly a yes, and has no word of refusal in it; everything else is a no or,
when nothing like an answer was heard, no answer yet.
"""

from __future__ import annotations

import itertools
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

# Enabled in the window because each one asks first. Running commands, downloading, extracting
# and driving a browser stay off: their effects cannot be shown on a card the way a file can.
CONFIRMED_TOOLS = ("write_file", "append_to_file", "delete_file")

# How long a question waits for an answer before it counts as a no.
ANSWER_SECONDS = 120.0

# What a card and the log show of a file's new content, and of a tool's result.
PREVIEW_CHARS = 600
LOGGED_CHARS = 300

YES, NO, NO_ANSWER, STOPPED, FAILED = "yes", "no", "no answer", "stopped", "error"


# ------------------------------------------------------------------ spoken answers

# A spoken yes: at most this many words. "Evet sil" is an answer; a sentence is not.
SPOKEN_WORDS = 5

_YES_WORDS = {
    "evet", "tamam", "olur", "onaylıyorum", "onayla", "onay", "peki", "eminim", "izin",
    "yes", "yeah", "yep", "sure", "ok", "okay", "allow", "confirm", "confirmed", "go", "ahead", "do", "it",
    # what is being allowed may follow the yes: "evet sil", "yes delete it"
    "sil", "yaz", "oluştur", "ekle", "kaydet", "ver", "veriyorum", "delete", "write", "create", "add", "save",
    "lütfen", "please", "efendim", "sir", "ediyorum", "yap",
}
_STRONG_YES = {"evet", "tamam", "olur", "onaylıyorum", "onayla", "peki", "eminim", "yes", "yeah", "yep",
               "sure", "ok", "okay", "allow", "confirm", "confirmed"}
_NO_WORDS = {
    "hayır", "yok", "iptal", "vazgeç", "vazgeçtim", "istemiyorum", "dur", "durdur", "bekle", "olmaz", "değil",
    "yapma", "etme", "silme", "yazma", "oluşturma", "ekleme", "kaydetme", "verme", "vermiyorum", "sakın",
    "no", "nope", "not", "don't", "dont", "cancel", "stop", "wait", "never", "deny", "decline",
}


def _words(text: str) -> list[str]:
    import re

    # "İptal".lower() is "i̇ptal" (i and a combining dot), which no word matches.
    text = (text or "").replace("İ", "i").replace("’", "'").lower()
    return re.findall(r"[\w']+", text)


def spoken_answer(text: str) -> str | None:
    """
    What a spoken answer to a question about a change means: YES, NO, or None when it is not an
    answer at all (a cough, a question back). Any word of refusal makes it a no, even next to a yes:
    "evet, yapma" is not a yes. A yes counts only when every word is one an answer is made of.
    """
    words = _words(text)
    if not words:
        return None
    if any(word in _NO_WORDS for word in words):
        return NO
    if (len(words) <= SPOKEN_WORDS and all(word in _YES_WORDS for word in words)
            and any(word in _STRONG_YES for word in words)):
        return YES
    return None


_SPOKEN = {
    "tr": {
        "Create File": "{name} dosyasını oluşturayım mı?",
        "Overwrite File": "{name} dosyasının üzerine yazayım mı?",
        "Write Sensitive File": "{name} önemli bir dosya. Üzerine yazayım mı?",
        "Append to File": "{name} dosyasına ekleyeyim mi?",
        "Delete File": "{name} dosyasını sileyim mi?",
        "": "Bu dosyayı değiştireyim mi?",
        "say": " Evet ya da hayır deyin.",
        "again": "Anlayamadım. Evet ya da hayır deyin.",
    },
    "en": {
        "Create File": "Shall I create {name}?",
        "Overwrite File": "Shall I overwrite {name}?",
        "Write Sensitive File": "{name} is an important file. Shall I overwrite it?",
        "Append to File": "Shall I add to {name}?",
        "Delete File": "Shall I delete {name}?",
        "": "Shall I change this file?",
        "say": " Say yes or no.",
        "again": "I did not catch that. Say yes or no.",
    },
}


def spoken_question(request: dict, language: str | None) -> str:
    """The question read out in a spoken turn: the file's name, not its whole path."""
    lines = _SPOKEN.get(language or "", _SPOKEN["en"])
    path = ""
    for line in str(request.get("details") or "").splitlines():
        if line.startswith("Path:"):
            path = line[5:].strip()
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    template = lines.get(request.get("operation") or "", lines[""]) if name else lines[""]
    return template.format(name=name) + lines["say"]


def spoken_retry(language: str | None) -> str:
    return _SPOKEN.get(language or "", _SPOKEN["en"])["again"]


def short(text: Any, limit: int) -> str:  # noqa: ANN401
    text = "" if text is None else str(text)
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)} characters)"


class AuditLog:
    """An append-only record of what Halcyon was asked to change and what happened, as JSON lines."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, entry: dict) -> None:
        """Append one entry. Raises OSError when it cannot be written: the caller must not go on."""
        line = json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **entry}, ensure_ascii=False)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Approvals:
    """
    The approval callback for `config.set_approval_callback`.

    `ask(request)` is how a question reaches the user. It gets a dict (id, operation, details,
    tool, preview) and returns YES, NO, NO_ANSWER or STOPPED; it blocks until then.

    The tool loop names each call just before it runs (`note_call`, the client's on_tool) and
    hands back its result (`note_result`), on the same thread as the tool's own question, so a
    question can show which call asked it and the log can say what the call did.
    """

    def __init__(self, ask: Callable[[dict], str] | None, log: AuditLog) -> None:
        self.ask = ask
        self.log = log
        self._ids = itertools.count(1)
        self._here = threading.local()

    # ------------------------------------------------------------ the tool loop

    def note_call(self, name: str, arguments: dict) -> None:
        self._here.call = (name, dict(arguments or {}))
        self._here.asked = []

    def note_result(self, name: str, result: str) -> None:
        asked = getattr(self._here, "asked", [])
        self._here.asked = []
        if not asked:
            return                        # a read: nothing was asked, nothing to record
        try:
            self.log.write({"event": "result", "id": asked[-1], "tool": name, "result": short(result, LOGGED_CHARS)})
        except OSError:
            pass                          # the change is made; failing the turn would not undo it

    # ------------------------------------------------------------ the question

    def __call__(self, operation: str, details: str) -> bool:
        name, arguments = getattr(self._here, "call", ("", {}))
        request = {
            "id": next(self._ids),
            "operation": operation,
            "details": details,
            "tool": name,
            "preview": short(arguments.get("content"), PREVIEW_CHARS) if "content" in arguments else "",
        }
        logged = {key: (short(value, LOGGED_CHARS) if key == "content" else value)
                  for key, value in arguments.items()}
        try:
            self.log.write({"event": "asked", "id": request["id"], "tool": name, "operation": operation,
                            "details": details, "arguments": logged})
        except OSError:
            return False                  # cannot be recorded: not done
        answer = self._answer(request)
        try:
            # How it was answered, and what was heard when it was said out loud (set by `ask`).
            self.log.write({"event": "answer", "id": request["id"], "answer": answer,
                            **{key: request[key] for key in ("via", "heard") if key in request}})
        except OSError:
            return False
        if answer == YES:
            asked = getattr(self._here, "asked", None)
            if asked is not None:
                asked.append(request["id"])
        return answer == YES

    def _answer(self, request: dict) -> str:
        if self.ask is None:
            return NO_ANSWER
        try:
            answer = self.ask(request)
        except Exception:  # noqa: BLE001 - a question that cannot be asked is a no
            return FAILED
        return answer if answer in (YES, NO, NO_ANSWER, STOPPED) else FAILED
