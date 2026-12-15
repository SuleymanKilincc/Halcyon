"""
A saved chat as a Markdown file, to keep, send or put in another program.

It holds what the window shows: who wrote what, the files that were attached, and whether a reply
was cut short. An attached file is named without its folder, because the file is made to be given
to others and a full path says the user's name. Pure Python with no window code.
"""

from __future__ import annotations

import re
import time

from core.attachments import name_of

WORDS = {
    "en": {"user": "You", "assistant": "Halcyon", "attached": "Attached", "untitled": "Chat", "spoken": "spoken",
           "interrupted": "interrupted", "stopped": "stopped", "error": "cut short by an error",
           "from": "A chat with Halcyon, {date}"},
    "tr": {"user": "Sen", "assistant": "Halcyon", "attached": "Ekli", "untitled": "Sohbet", "spoken": "sesli",
           "interrupted": "yarıda kesildi", "stopped": "durduruldu", "error": "bir hata yüzünden yarım kaldı",
           "from": "Halcyon ile bir sohbet, {date}"},
}

NAME_CHARS = 80
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Names Windows keeps for devices, with or without an ending.
_RESERVED = re.compile(r"^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.IGNORECASE)


def closed(text: str) -> str:
    """The text with its last code block closed: a reply that was stopped inside one would otherwise
    turn the rest of the file into code."""
    fence = ""
    for line in text.splitlines():
        match = _FENCE.match(line)
        if not match:
            continue
        marks, after = match.groups()
        if not fence:
            if not (marks[0] == "`" and "`" in after):       # ```x``` on one line is inline code
                fence = marks
        elif marks[0] == fence[0] and len(marks) >= len(fence) and not after.strip():
            fence = ""
    return f"{text}\n{fence}" if fence else text


def _code(text: str) -> str:
    """Inline code that may hold backticks itself."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    ticks = "`" * (longest + 1)
    space = " " if longest else ""
    return f"{ticks}{space}{text}{space}{ticks}"


def to_markdown(chat: dict, messages: list[dict], language: str = "en") -> str:
    """`chat` is {title, created}; `messages` are what ui.history.History.messages returns."""
    words = WORDS.get(language, WORDS["en"])
    date = time.strftime("%Y-%m-%d", time.localtime(chat["created"]))
    parts = [f"# {chat['title']}", f"*{words['from'].format(date=date)}*"]
    for message in messages:
        notes = [words["spoken"]] if message.get("via") == "voice" else []
        if message.get("status") in ("interrupted", "stopped", "error"):
            notes.append(words[message["status"]])
        note = f" ({', '.join(notes)})" if notes else ""
        parts.append(f"## {words[message['role']]}{note}")
        if message["text"].strip():
            parts.append(closed(message["text"].strip("\n")))
        if message.get("files"):
            parts.append("\n".join(f"- {words['attached']}: {_code(name_of(path))}" for path in message["files"]))
    return "\n\n".join(parts) + "\n"


def file_name(title: str, language: str = "en") -> str:
    """A name for the file that every system takes, from the chat's title."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]+', " ", title)
    name = " ".join(name.split())[:NAME_CHARS].strip(" .…")
    if not name:
        name = WORDS.get(language, WORDS["en"])["untitled"]
    elif _RESERVED.match(name):
        name = f"_{name}"
    return f"{name}.md"
