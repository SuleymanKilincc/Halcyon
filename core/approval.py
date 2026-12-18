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
import os
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable

# Enabled in the window because each one asks first. Driving a browser stays off: what it would do
# on a page cannot be shown on a card beforehand.
CONFIRMED_TOOLS = ("write_file", "append_to_file", "delete_file", "execute_terminal_command",
                   "download_file", "extract_archive")

# Questions only a click answers. A command can do far more than one file change, and a misheard
# "evet" must not run one; a web address has to be read, not heard. In a spoken turn the voice says
# to answer on the screen.
USE_TOOL = "Use Tool"             # a tool of a connected program (core/mcp.py)
SCREEN_ONLY = ("Run Command", "Download File", USE_TOOL)

# What is remembered about the user (core/memory.py). The question is the fact itself, and the log
# never holds it: a fact the user deletes must not live on there.
MEMORY = ("Remember", "Forget")

# How long a question waits for an answer before it counts as a no.
ANSWER_SECONDS = 120.0

# What a card shows of a file's new content: all of it, or the change is refused (a yes must not
# cover text nobody could see; found in review). And what the log keeps of content and results.
PREVIEW_CHARS = 20_000
LOGGED_CHARS = 300

YES, NO, NO_ANSWER, STOPPED, FAILED = "yes", "no", "no answer", "stopped", "error"
# "Allow in this chat": a yes, and the same kind of change is not asked about again in this chat.
ALWAYS = "always"
# What a yes for the whole chat may cover: making and adding to ordinary files. Never deleting, never
# a sensitive file, a command, a download or a connected program: those are asked about every time.
CHAT_ALLOWED = ("Create File", "Overwrite File", "Append to File")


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
        "Append to Sensitive File": "{name} önemli bir dosya. Ekleyeyim mi?",
        "": "Bu dosyayı değiştireyim mi?",
        "Run Command": "Bir komut çalıştırmak istiyorum. Komutu ekranda okuyup oradan onaylayın.",
        "Use Tool": "Bağlı bir programın aracını kullanmak istiyorum. Ekranda okuyup oradan onaylayın.",
        "Download File": "Bir dosya indirmek istiyorum. Adresi ekranda okuyup oradan onaylayın.",
        "Extract Archive": "Arşivi {name} klasörüne açayım mı?",
        "Remember": "Şunu aklımda tutayım mı: {name}",
        "Forget": "Şunu unutayım mı: {name}",
        "say": " Evet ya da hayır deyin.",
        "again": "Anlayamadım. Evet ya da hayır deyin.",
    },
    "en": {
        "Create File": "Shall I create {name}?",
        "Overwrite File": "Shall I overwrite {name}?",
        "Write Sensitive File": "{name} is an important file. Shall I overwrite it?",
        "Append to File": "Shall I add to {name}?",
        "Delete File": "Shall I delete {name}?",
        "Append to Sensitive File": "{name} is an important file. Shall I add to it?",
        "": "Shall I change this file?",
        "Run Command": "I would like to run a command. Read it on the screen and answer there.",
        "Use Tool": "I would like to use a tool of a connected program. Read it on the screen and answer there.",
        "Download File": "I would like to download a file. Read the address on the screen and answer there.",
        "Extract Archive": "Shall I extract the archive into {name}?",
        "Remember": "Shall I remember this: {name}",
        "Forget": "Shall I forget this: {name}",
        "say": " Say yes or no.",
        "again": "I did not catch that. Say yes or no.",
    },
}


def spoken_question(request: dict, language: str | None) -> str:
    """The question read out in a spoken turn: the file's name, not its whole path."""
    lines = _SPOKEN.get(language or "", _SPOKEN["en"])
    if request.get("operation") in SCREEN_ONLY:
        return lines[request["operation"]]
    if request.get("operation") in MEMORY:
        fact = str(request.get("details") or "").rstrip(" .!?")
        return lines[request["operation"]].format(name=fact) + "." + lines["say"]
    path = ""
    for line in str(request.get("details") or "").splitlines():
        if line.startswith("Path:"):
            path = line[5:].strip()
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    template = lines.get(request.get("operation") or "", lines[""]) if name else lines[""]
    return template.format(name=name) + lines["say"]


def spoken_retry(language: str | None) -> str:
    return _SPOKEN.get(language or "", _SPOKEN["en"])["again"]


def visible(text: Any) -> str:  # noqa: ANN401
    """Text for one field of a card: hidden and line-breaking characters shown as \\uXXXX, so a
    name or an address cannot add a line that passes for another field (found in review)."""
    return "".join(f"\\u{ord(char):04X}" if unicodedata.category(char) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp")
                   else char for char in str(text))


def _scrubbed(value: Any, scrub: Callable[[str], str]) -> Any:  # noqa: ANN401
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {key: _scrubbed(item, scrub) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrubbed(item, scrub) for item in value]
    return value


def short(text: Any, limit: int) -> str:  # noqa: ANN401
    text = "" if text is None else str(text)
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)} characters)"


RECENT_LINES = 4000   # how much of the record the settings read: a few hundred questions


class AuditLog:
    """
    An append-only record of what Halcyon was asked to change and what happened, as JSON lines.

    `keep=False` (`python -m ui --no-history`) keeps the record in memory only: nothing about the
    files asked about is left on disk. `path` still names where it would be, and its folder is
    still guarded (`Approvals.protected`).
    """

    def __init__(self, path: Path, keep: bool = True) -> None:
        self.path = Path(path)
        self.keep = keep
        self._memory: list[str] = []
        self._lock = threading.Lock()

    def write(self, entry: dict) -> None:
        """Append one entry. Raises when it cannot be written: the caller must not go on."""
        line = json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **entry}, ensure_ascii=False)
        with self._lock:
            if not self.keep:
                self._memory.append(line)
                return
            folder = self.path.parent
            folder.mkdir(parents=True, exist_ok=True)
            _owner_only(folder, 0o700)
            new = not self.path.exists()
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            if new:
                _owner_only(self.path, 0o600)

    def entries(self) -> list[dict]:
        with self._lock:
            lines = list(self._memory) if not self.keep else (
                self.path.read_text(encoding="utf-8").splitlines() if self.path.is_file() else [])
        return [json.loads(line) for line in lines if line.strip()]

    def recent(self, limit: int = 40) -> list[dict]:
        """
        The latest questions, newest first, for the settings: one record per question with what was
        asked, the answer and the result's first line. Read from the last `RECENT_LINES` lines only,
        so a long record does not slow the settings down. A line that cannot be read is skipped.
        """
        with self._lock:
            lines = list(self._memory) if not self.keep else (
                self.path.read_text(encoding="utf-8", errors="replace").splitlines() if self.path.is_file() else [])
        records: dict[tuple, dict] = {}
        for line in lines[-RECENT_LINES:]:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            run, event = entry.get("run"), entry.get("event")
            if event in ("asked", "refused"):
                records[(run, entry.get("id"))] = {
                    "time": str(entry.get("time", "")), "operation": str(entry.get("operation", "")),
                    "details": str(entry.get("details", "")), "answer": "refused" if event == "refused" else "",
                    "via": "", "result": str(entry.get("reason", "")) if event == "refused" else ""}
            elif event == "answer" and (run, entry.get("id")) in records:
                records[(run, entry.get("id"))].update(answer=str(entry.get("answer", "")), via=str(entry.get("via", "")))
            elif event == "result":
                first = short(str(entry.get("result", "")).strip().split("\n")[0], 200)
                for number in entry.get("ids") or [entry.get("id")]:
                    if (run, number) in records:
                        records[(run, number)]["result"] = first
        return list(reversed(list(records.values())))[:max(0, int(limit))]


def _owner_only(path: Path, mode: int) -> None:
    """As the chats (ui/history.py): owner only on Linux and macOS; the profile's access list on Windows."""
    if os.name == "posix":
        os.chmod(path, mode)


# Names Windows gives to devices, in any folder and with any extension: "NUL.txt" is the null
# device, so a "created" file would be nowhere.
_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
            *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}


def _same(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def target_of(details: str) -> Path | None:
    """The file a question is about: its "Path:" line (tools.py writes one in every question)."""
    for line in str(details or "").splitlines():
        if line.startswith("Path:"):
            text = line[5:].strip()
            return Path(text) if text else None
    return None


class Approvals:
    """
    The approval callback for `config.set_approval_callback`.

    `ask(request)` is how a question reaches the user. It gets a dict (id, operation, details,
    tool, preview) and returns YES, NO, NO_ANSWER or STOPPED; it blocks until then. `tell(event)`
    gives the page what the user did not just decide: the final answer as recorded
    (`confirm_done`), what the tool then did (`confirm_result`), and a change refused without
    asking (`confirm` with `refused`).

    The tool loop names each call just before it runs (`note_call`, the client's on_tool) and
    hands back its result (`note_result`), on the same thread as the tool's own question, so a
    question can show which call asked it and the log can say what the call did.

    Some changes are refused without asking, because a yes to them could not mean what the card
    says (found in review): anything in a `protected` folder (Halcyon's own data: the chats and
    this log), a Windows device name, a target that exists and is not a file, and content too long
    to show on the card in full.
    """

    def __init__(self, ask: Callable[[dict], str] | None, log: AuditLog,
                 tell: Callable[[dict], None] | None = None, protected: tuple = ()) -> None:
        self.ask = ask
        self.log = log
        self.tell = tell
        self.protected = tuple(Path(folder) for folder in protected)
        # Question numbers start at 1 in every run; the run's own id tells the runs apart in the log.
        self.run = uuid.uuid4().hex[:12]
        self._ids = itertools.count(1)
        self._here = threading.local()
        self.allowed: set[str] = set()     # operations allowed for the chat on screen (ALWAYS)

    def forget_allowed(self) -> None:
        """Another chat: everything is asked about again."""
        self.allowed = set()

    def _write(self, entry: dict) -> bool:
        if entry.get("tool") == "download_file" or entry.get("operation") == "Download File":
            # A web address can carry a password or a token: the log keeps the site and the path,
            # not those (found in review). The card still shows the whole address.
            from core.downloads import redacted
            entry = _scrubbed(entry, redacted)
        try:
            self.log.write({"run": self.run, **entry})
            return True
        except Exception:  # noqa: BLE001 - not only OSError: a lone surrogate fails the encoding
            return False

    def _tell(self, event: dict) -> None:
        if self.tell is not None:
            try:
                self.tell(event)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ the tool loop

    def note_call(self, name: str, arguments: dict) -> None:
        self._here.call = (name, dict(arguments or {}))
        self._here.asked = []

    def note_result(self, name: str, result: str) -> None:
        asked = getattr(self._here, "asked", [])
        self._here.asked = []
        if not asked:
            return                        # a read: nothing was asked, nothing to record
        # Every question of the call gets the result, a declined one too ("cancelled by user").
        recorded = self._write({"event": "result", "id": asked[-1], "ids": asked, "tool": name,
                                "result": short(result, LOGGED_CHARS)})
        for number in asked:
            # The change is made (or not) already: failing the turn would not undo it, but the
            # card says the record is missing (found in review).
            self._tell({"type": "confirm_result", "id": number, "result": short(result, LOGGED_CHARS),
                        "recorded": recorded})

    # ------------------------------------------------------------ the question

    def _command(self, name: str, arguments: dict, details: str) -> tuple[str, str]:
        """The command a question is about, and why it cannot be asked about ("" when it can)."""
        from core.commands import command_of, refusal

        shown = command_of(details)
        if name == "execute_terminal_command" and "command" in arguments:
            # The call's own argument is what runs; the card must show exactly that (found in review).
            command = str(arguments["command"])
            if command != shown:
                return command, "the question does not show the command that would run"
        else:
            command = shown
        return command, refusal(command, self.protected)

    def report_refusal(self, operation: str, details: str, reason: str) -> None:
        """A tool refused something before asking: the window shows it without buttons, and it is logged."""
        name, _ = getattr(self._here, "call", ("", {}))
        request = {"id": next(self._ids), "operation": operation, "details": short(details, LOGGED_CHARS),
                   "tool": name, "preview": ""}
        if operation == "Run Command":
            from core.commands import command_of, facts_of
            request.update(command=short(command_of(details), LOGGED_CHARS), facts=facts_of(details))
        self._write({"event": "refused", "id": request["id"], "tool": name, "operation": operation,
                     "details": request["details"], "reason": reason})
        self._tell({"type": "confirm", **request, "refused": reason})

    def _refusal(self, target: Path | None, arguments: dict, operation: str = "", details: str = "") -> str:
        if operation == "Run Command":
            name, _ = getattr(self._here, "call", ("", {}))
            return self._command(name, arguments, details)[1]
        content = arguments.get("content")
        if content is not None and len(str(content)) > PREVIEW_CHARS:
            return f"the new content is {len(str(content))} characters, more than the card can show in full"
        if target is None:
            return ""
        if target.name.split(".")[0].upper() in _DEVICES:
            return f"{target.name} is a device name on Windows, not a file"
        try:
            real = target.resolve()
        except (OSError, RuntimeError):
            return "the path cannot be followed"
        for folder in self.protected:
            try:
                guarded = folder.resolve()
            except (OSError, RuntimeError):
                guarded = folder
            if _same(real) == _same(guarded) or _same(real).startswith(_same(guarded) + os.sep):
                return "it is Halcyon's own data (the chats and the record of changes)"
        if real.exists() and not real.is_file():
            return "it exists and is not a file"
        return ""

    def __call__(self, operation: str, details: str) -> bool:
        name, arguments = getattr(self._here, "call", ("", {}))
        target = None if operation in (*MEMORY, USE_TOOL) else target_of(details)
        if target is not None:
            try:
                real = target.resolve()
                if _same(real) != _same(target.absolute()):
                    # A link: the card shows where the change really lands (found in review).
                    details = f"{details}\nReally: {real}"
            except (OSError, RuntimeError):
                pass
        request = {
            "id": next(self._ids),
            "operation": operation,
            "details": details,
            "tool": name,
            "preview": str(arguments["content"]) if "content" in arguments and operation != USE_TOOL else "",
        }
        if operation == "Run Command":
            # Shown in a field of its own, apart from the shell, folder and time limit, so no line
            # of the command can pass for one of them on the card (found in review).
            from core.commands import facts_of
            request.update(command=self._command(name, arguments, details)[0], facts=facts_of(details))
        logged = {key: (short(value, LOGGED_CHARS) if key == "content" else value)
                  for key, value in arguments.items()}
        recorded = details
        if operation in MEMORY:
            recorded, logged = f"{len(details)} characters, not recorded here", {}
        elif operation == USE_TOOL:
            # Which tool, and the beginning of what was sent to it.
            recorded = "\n".join(details.splitlines()[:2])
            logged = {key: short(value, LOGGED_CHARS) for key, value in arguments.items()}
        refused = self._refusal(target, arguments, operation, details)
        if refused:
            self._write({"event": "refused", "id": request["id"], "tool": name, "operation": operation,
                         "details": recorded, "reason": refused})
            shown = {key: short(request[key], LOGGED_CHARS) for key in ("details", "command") if key in request}
            self._tell({"type": "confirm", **{**request, "preview": "", **shown}, "refused": refused})
            return False
        if not self._write({"event": "asked", "id": request["id"], "tool": name, "operation": operation,
                            "details": recorded, "arguments": logged}):
            return False                  # cannot be recorded: not done, and not asked
        if operation in self.allowed and operation in CHAT_ALLOWED:
            self._tell({"type": "confirm", **request, "allowed": True})
            answer, request["via"] = YES, "allowed for this chat"
        else:
            answer = self._answer(request)
            if answer == ALWAYS:
                answer = YES
                if operation in CHAT_ALLOWED:
                    self.allowed.add(operation)
        # How it was answered, and what was heard when it was said out loud (set by `ask`).
        if not self._write({"event": "answer", "id": request["id"], "answer": answer,
                            **{key: request[key] for key in ("via", "heard") if key in request}}):
            answer = FAILED               # a yes that cannot be recorded is not acted on
        asked = getattr(self._here, "asked", None)
        if asked is not None:
            asked.append(request["id"])
        self._tell({"type": "confirm_done", "id": request["id"], "answer": answer})
        return answer == YES

    def _answer(self, request: dict) -> str:
        if self.ask is None:
            return NO_ANSWER
        try:
            answer = self.ask(request)
        except Exception:  # noqa: BLE001 - a question that cannot be asked is a no
            return FAILED
        return answer if answer in (YES, ALWAYS, NO, NO_ANSWER, STOPPED) else FAILED
