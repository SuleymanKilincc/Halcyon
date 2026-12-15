"""
What the user asked Halcyon to remember: a short list of facts, kept between chats.

- **Only what the user chose.** A fact is added by hand in the settings, or by the model's
  `remember` tool, which shows the fact and waits for a yes (core/approval.py). Nothing is picked
  up silently, and once a web page is in the turn the tools are refused (core/llm.py), because a
  page could ask for something to be remembered and have it said in every chat after.
- **Small, and given whole.** Every fact goes into the system prompt of every turn, so the list is
  kept short enough to leave room for the conversation. Choosing the facts that matter by meaning
  would need a second model and is not worth it at this size.
- **Deleted for real.** The file is SQLite with `secure_delete`, as the chats are, and the record
  of changes says that a fact was added or removed, never what it was.

Pure Python with the standard library, except the two tools, which need langchain_core.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any

FACT_CHARS = 200          # one fact: a sentence, not a document
TOTAL_CHARS = 2400        # all of them, about 800 tokens of the 8k context

REMEMBER, FORGET = "Remember", "Forget"      # the operations a card asks about
OPERATIONS = (REMEMBER, FORGET)
TOOLS = ("remember", "forget")

# Why a fact was not kept.
EMPTY, LONG, FULL, KNOWN = "empty", "long", "full", "known"


# Measured on the 9B model (docs/UI.md). Facts in the first person ("Tezim ...") were denied or
# repeated as the assistant's own; facts in the second ("Teziniz ...") were forgotten less reliably.
# Without the last sentence it asked whether to forget, which is what the tool's card asks.
STATEMENT = (
    "What you remember from earlier conversations, because the user asked you to. 'The user' ('kullanıcı') in "
    "this list is the person you are talking to now, so say 'your thesis' ('teziniz'), never 'the user's thesis' "
    "('kullanıcının tezi'). Use a fact when it matters to the request, and do not bring it up otherwise. The "
    "numbers are only for the forget tool: never say them. When the user asks you to forget one, your first "
    "output is the call to forget with its number.")


class FactProblem(ValueError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def clean(text: object) -> str:
    """One line, without control or invisible characters: a fact is one item of a list in the prompt."""
    kept = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c
                   for c in str(text or "") if unicodedata.category(c) not in ("Cf", "Co", "Cs"))
    return " ".join(kept.split())


def _same(text: str) -> str:
    return text.translate(str.maketrans({"İ": "i", "I": "i", "ı": "i"})).casefold().rstrip(" .!")


class Memory:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()
        if os.name == "posix":          # on Windows the profile's access list keeps others out
            os.chmod(self.path.parent, 0o700)
            os.chmod(self.path, 0o600)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        try:
            self._db.execute("PRAGMA secure_delete = ON")
            # AUTOINCREMENT: a number is never used again, so a "forget 3" that comes late cannot
            # reach a newer fact.
            self._db.execute("CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                             "text TEXT NOT NULL, created REAL NOT NULL)")
            self._db.commit()
        except sqlite3.Error:
            self._db.close()
            raise

    def _rows(self) -> list[dict]:
        return [{"id": row[0], "text": row[1]} for row in self._db.execute("SELECT id, text FROM facts ORDER BY id")]

    def facts(self) -> list[dict]:
        with self._lock:
            return self._rows()

    def get(self, number: int) -> str | None:
        return next((fact["text"] for fact in self.facts() if fact["id"] == number), None)

    def _check(self, text: object, rows: list[dict]) -> str:
        fact = clean(text)
        if not fact:
            raise FactProblem(EMPTY, "There is nothing to remember in that.")
        if len(fact) > FACT_CHARS:
            raise FactProblem(LONG, f"That is {len(fact)} characters; one fact can have {FACT_CHARS}. Shorten it.")
        if any(_same(row["text"]) == _same(fact) for row in rows):
            raise FactProblem(KNOWN, "That is remembered already.")
        if sum(len(row["text"]) for row in rows) + len(fact) > TOTAL_CHARS:
            raise FactProblem(FULL, "The memory is full. The user can delete facts in the settings.")
        return fact

    def check(self, text: object) -> str:
        """The fact as it would be kept, or FactProblem: asked before the user is."""
        return self._check(text, self.facts())

    def add(self, text: object) -> dict:
        with self._lock, self._db:
            fact = self._check(text, self._rows())
            cursor = self._db.execute("INSERT INTO facts (text, created) VALUES (?, ?)", (fact, time.time()))
            return {"id": int(cursor.lastrowid), "text": fact}

    def delete(self, number: int) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM facts WHERE id = ?", (number,)).rowcount > 0

    def delete_all(self) -> int:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM facts").rowcount

    def statement(self) -> str:
        """The part of the system prompt that holds the facts; "" when there are none."""
        facts = self.facts()
        if not facts:
            return ""
        return STATEMENT + "\n" + "\n".join(f"{fact['id']}. {fact['text']}" for fact in facts)

    def close(self) -> None:
        with self._lock:
            self._db.close()


def memory_tools(memory: Memory) -> list[Any]:
    """The model's `remember` and `forget`, which ask the user through the window's approval callback."""
    from langchain_core.tools import tool

    import config

    def allowed(operation: str, fact: str) -> bool:
        ask = config.get_approval_callback()
        return bool(ask is not None and ask(operation, fact))      # no one to ask is a no

    @tool
    def remember(fact: str) -> str:
        """Keep one fact for all later conversations, when the user asks you to remember it. One short sentence in the user's language, about "the user" ("kullanıcı" in Turkish): "Kullanıcının kedisinin adı Pamuk.", "The user's cat is called Pamuk."."""
        try:
            kept = memory.check(fact)
            if not allowed(REMEMBER, kept):
                return "❌ Operation cancelled by user"
            memory.add(kept)
        except FactProblem as problem:
            return f"{'✓' if problem.reason == KNOWN else '❌'} {problem}"
        except sqlite3.Error:
            return "❌ It could not be saved."
        return "✓ Remembered."

    @tool
    def forget(number: int) -> str:
        """Delete one remembered fact, by its number in the list of what you remember, when the user asks you to forget it."""
        fact = memory.get(number)
        if fact is None:
            return f"❌ There is no remembered fact with the number {number}."
        if not allowed(FORGET, fact):
            return "❌ Operation cancelled by user"
        try:
            memory.delete(number)
        except sqlite3.Error:
            return "❌ It could not be deleted."
        return "✓ Forgotten."

    return [remember, forget]
