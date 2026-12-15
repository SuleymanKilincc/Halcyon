"""
Files attached to a typed message: how the model is told about them.

A message and its files travel apart, from the page to the saved chat, and meet only here, in the
text the model is given. Joined earlier, the list of paths changed what a typed "yes" meant to the
mode switch, gave every chat started with a file the same title, and let a file name with
backticks in it redraw the message (all found in review).

The wording is the one measured in docs/UI.md: the 9B model read the file in 20 of 20 turns.
"""

from __future__ import annotations

from collections.abc import Iterable

from voice.language import guess_language

ATTACH_LIMIT = 10          # files on one message; the page keeps to it and says so
LABEL = {"tr": "Ekli dosyalar:", "en": "Attached files:"}
LOOK = {"tr": "Ekli dosyalara bak.", "en": "Look at the attached files."}


def clean(files: object) -> list[str]:
    """The paths the page sent: text only, each once, no more than a message may carry."""
    if not isinstance(files, (list, tuple)):
        return []
    return list(dict.fromkeys(f for f in files if isinstance(f, str) and f))[:ATTACH_LIMIT]


def name_of(path: str) -> str:
    """The last part of a path, whichever way its slashes lean."""
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or path


def request(text: str, files: Iterable[str] | None, language: str | None = None) -> str:
    """The text and its files as one request for the model; the text as it is when there are none."""
    files = list(files or ())
    if not files:
        return text
    language = language or guess_language(text or " ".join(name_of(f) for f in files))
    key = "tr" if language == "tr" else "en"
    lines = [f"- {f}" if "`" in f else f"- `{f}`" for f in files]
    return f"{text or LOOK[key]}\n\n{LABEL[key]}\n" + "\n".join(lines)
