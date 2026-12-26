"""
How Halcyon addresses the user: chosen when the window first opens, changed in the settings.

Until December 2026 every user was "sir", or "efendim" in Turkish. Said to everybody it is wrong for
some and too much for others, and Turkish also has to choose between "siz" and "sen", which nothing
settled. The choice is one small file beside the chats, so the voice command line reads it too.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

PLAIN, CASUAL, FORMAL, NAME = KINDS = ("plain", "casual", "formal", "name")
FILE = "address.json"
LONGEST_NAME = 40

# Asked for a message to a relative, two large models put "efendim" in it too.
_FOR_OTHERS = "Not in a text you write for the user to send to somebody: that is in the user's own voice."


@dataclass(frozen=True)
class Address:
    kind: str = PLAIN
    name: str = ""
    lady: bool = False          # formal, in English: "ma'am" and not "sir"

    def statement(self, language: str | None = None) -> str:
        """
        What the model is told, after the rest of the system prompt: only what the language of this
        turn needs, or both when it is not known. Kept short, because every line here weakens the
        ones about short answers.
        """
        turkish = {PLAIN: "In Turkish use 'siz', never 'sen' ('Dosyayı buldum, açabilirsiniz.').",
                   CASUAL: "In Turkish use 'sen', never 'siz' ('Dosyanı buldum, açabilirsin.').",
                   FORMAL: "In Turkish use 'siz', never 'sen' ('Dosyanızı buldum efendim.').",
                   NAME: "In Turkish use 'sen', never 'siz' ('Dosyanı buldum.')."}[self.kind]
        lines = [] if language == "en" else [turkish]
        if self.kind == FORMAL:
            title = {"tr": "'efendim'", "en": "'ma'am'" if self.lady else "'sir'"}
            called = title.get(language or "", f"{title['tr']} in Turkish or {title['en']} in English")
            lines.append(f"Call the user {called} now and then, not in every reply. {_FOR_OTHERS}")
        elif self.kind == NAME:
            lines.append(f"The user's name is {json.dumps(self.name, ensure_ascii=False)}: say it now and then, not "
                         f"in every reply. {_FOR_OTHERS}")
        else:
            lines.append("Never call the user 'sir', 'ma'am' or 'efendim'.")
        return " ".join(lines)

    def reminder(self, language: str | None) -> str:
        """
        The same in a few words, for a model that gets a note after each question (core/llm.py
        STYLE_NOTES). Measured on 26 December 2026: with the statement alone, MiMo slid into "sen" in
        most plain answers.
        """
        if language != "tr":
            return ""
        if self.kind in (PLAIN, FORMAL):
            return "Speak to the user with 'siz' ('yapabilirsiniz', 'isterseniz'), never with 'sen'."
        return "Speak to the user with 'sen' ('yapabilirsin', 'istersen'), never with 'siz'."


def checked(kind: object, name: object = "", lady: object = False) -> Address | None:
    """The address the page or the file asked for, or None when it is not one."""
    # One short line: the name goes into the system prompt.
    name = " ".join("".join(c if c.isprintable() else " " for c in str(name or "")).split())[:LONGEST_NAME].strip()
    if kind not in KINDS or (kind == NAME and not name):
        return None
    return Address(str(kind), name if kind == NAME else "", kind == FORMAL and lady is True)


def load(folder: str | Path) -> Address | None:
    """What was chosen, or None when nothing was yet (or the file cannot be read)."""
    try:
        found = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
        return checked(found.get("kind"), found.get("name"), found.get("lady"))
    except (OSError, ValueError, AttributeError):
        return None


def save(folder: str | Path, address: Address) -> bool:
    path = Path(folder) / FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(address), ensure_ascii=False), encoding="utf-8")
        return True
    except OSError:
        return False
