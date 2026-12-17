"""
Conversations kept on this computer, so the window can list them, reopen them and carry on.

One SQLite file, in the user's own application data folder (never the cloud, never the repo):

    Windows   %LOCALAPPDATA%\\Halcyon\\history.db
    elsewhere ~/.local/share/halcyon/history.db
    HALCYON_DATA=<folder> puts it somewhere else; `python -m ui --no-history` keeps nothing.

What is kept is what the page showed: the user's messages and the replies, with how each was
given (typed or spoken). Tool results are not kept, and neither are errors.

Deleting means deleting: `secure_delete` makes SQLite overwrite the freed pages with zeros, so a
deleted conversation cannot be read back out of the file afterwards, and the journal is the
default rollback one (a write-ahead log would keep old pages in a second file for a while).

The page and the session call this from different threads, so one connection is shared under
a lock. Pure Python with the standard library; tests use a file in a temporary folder.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

TITLE_CHARS = 48

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id       INTEGER PRIMARY KEY,
    title    TEXT    NOT NULL,
    pinned   INTEGER NOT NULL DEFAULT 0,
    created  REAL    NOT NULL,
    updated  REAL    NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id       INTEGER PRIMARY KEY,
    chat_id  INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role     TEXT    NOT NULL,
    text     TEXT    NOT NULL,
    via      TEXT    NOT NULL DEFAULT 'text',
    status   TEXT    NOT NULL DEFAULT '',
    created  REAL    NOT NULL,
    folded   TEXT    NOT NULL DEFAULT '',
    files    TEXT    NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS projects (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    folder       TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    created      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_chat ON messages(chat_id, id);
"""


def default_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("HALCYON_DATA"):
        return Path(env["HALCYON_DATA"]) / "history.db"
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "Halcyon" / "history.db"
    return Path.home() / ".local" / "share" / "halcyon" / "history.db"


def _owner_only(path: Path, mode: int) -> None:
    """
    Chats are private: on Linux and macOS the folder and the file are made readable by their owner
    only, whatever the umask (found in review). On Windows the folder is in the user's own
    profile, whose access list already keeps other users out; chmod there cannot express it.
    """
    if os.name == "posix":
        os.chmod(path, mode)


def _fold(text: str) -> str:
    """
    Text for matching: lower case, with every i (I, İ, ı, i) the same letter. Folding the Turkish
    way (I to ı) would miss "I think" when searching "i think"; folding the English way misses
    "ISTANBUL" for "istanbul". Treating them as one letter finds both.
    """
    text = (text or "").translate(str.maketrans({"İ": "i", "I": "i", "ı": "i"}))
    return text.casefold()


def title_from(text: str) -> str:
    """A chat's first title: its first message on one line, cut at a word."""
    line = " ".join(text.split())
    if len(line) <= TITLE_CHARS:
        return line or "…"
    cut = line[:TITLE_CHARS].rsplit(" ", 1)[0] or line[:TITLE_CHARS]
    return cut.rstrip(" ,.;:") + "…"


class History:
    def __init__(self, path: Path | str | None = None, clock=time.time) -> None:  # noqa: ANN001
        self.path = Path(path) if path is not None else default_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _owner_only(self.path.parent, 0o700)
        if not self.path.exists():
            self.path.touch()
        _owner_only(self.path, 0o600)
        self._clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        try:
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("PRAGMA secure_delete = ON")
            self._db.create_function("fold", 1, _fold, deterministic=True)
            self._db.executescript(SCHEMA)
            self._add_folded()
            self._db.commit()
        except sqlite3.Error:
            self._db.close()        # a damaged file: nothing left open behind the error
            raise

    def _add_folded(self) -> None:
        """
        A file from before search kept no matching copy of each message: add the column and fill
        it once. The copy is what search reads, so it runs in SQLite, stops at its limit, and does
        not fold the whole history again on every key (found in review: 2.6 s a search on 100 000
        messages, measured).
        """
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(messages)")}
        if "folded" not in columns:
            self._db.execute("ALTER TABLE messages ADD COLUMN folded TEXT NOT NULL DEFAULT ''")
            self._db.execute("UPDATE messages SET folded = fold(text)")
        if "files" not in columns:      # from before files could be attached
            self._db.execute("ALTER TABLE messages ADD COLUMN files TEXT NOT NULL DEFAULT ''")
        if "project_id" not in {row[1] for row in self._db.execute("PRAGMA table_info(chats)")}:
            self._db.execute("ALTER TABLE chats ADD COLUMN project_id INTEGER")     # NULL: in no project

    # ------------------------------------------------------------------ writing

    def create(self, title: str, project: int | None = None) -> int:
        now = self._clock()
        with self._lock, self._db:
            cursor = self._db.execute("INSERT INTO chats (title, created, updated, project_id) VALUES (?, ?, ?, ?)",
                                      (title_from(title), now, now, project))
            return int(cursor.lastrowid)

    def add(self, chat_id: int, role: str, text: str, via: str = "text", status: str = "",
            files: list[str] | None = None) -> bool:
        """Save a message. `files` are the paths attached to it; search finds them too."""
        now = self._clock()
        folded = _fold("\n".join([text, *(files or [])]))
        with self._lock, self._db:
            if self._db.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone() is None:
                return False            # deleted while the reply was being written
            self._db.execute("INSERT INTO messages (chat_id, role, text, via, status, created, folded, files) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (chat_id, role, text, via, status, now, folded, json.dumps(files) if files else ""))
            self._db.execute("UPDATE chats SET updated = ? WHERE id = ?", (now, chat_id))
            return True

    def rename(self, chat_id: int, title: str) -> bool:
        title = " ".join((title or "").split())[:120]
        if not title:
            return False
        with self._lock, self._db:
            return self._db.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat_id)).rowcount > 0

    def pin(self, chat_id: int, pinned: bool) -> bool:
        with self._lock, self._db:
            return self._db.execute("UPDATE chats SET pinned = ? WHERE id = ?",
                                    (1 if pinned else 0, chat_id)).rowcount > 0

    def delete(self, chat_id: int) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM chats WHERE id = ?", (chat_id,)).rowcount > 0

    def delete_all(self) -> int:
        """Every chat and message, overwritten on disk like a single delete. Returns how many chats."""
        with self._lock, self._db:
            return self._db.execute("DELETE FROM chats").rowcount

    def save_project(self, number: int | None, name: str, folder: str, instructions: str) -> int | None:
        """A new project (number None) or a change to one. Its number, or None when it is gone."""
        with self._lock, self._db:
            if number is None:
                return int(self._db.execute("INSERT INTO projects (name, folder, instructions, created) VALUES (?, ?, ?, ?)",
                                            (name, folder, instructions, self._clock())).lastrowid)
            changed = self._db.execute("UPDATE projects SET name = ?, folder = ?, instructions = ? WHERE id = ?",
                                       (name, folder, instructions, number)).rowcount
            return number if changed else None

    def delete_project(self, number: int) -> bool:
        """Delete a project. Its chats stay, in no project, and nothing in its folder is touched."""
        with self._lock, self._db:
            self._db.execute("UPDATE chats SET project_id = NULL WHERE project_id = ?", (number,))
            return self._db.execute("DELETE FROM projects WHERE id = ?", (number,)).rowcount > 0

    def move(self, chat_id: int, project: int | None) -> bool:
        """Put a chat in a project, or in none. Its place in the list by time does not change."""
        with self._lock, self._db:
            if project is not None and self._db.execute("SELECT 1 FROM projects WHERE id = ?", (project,)).fetchone() is None:
                return False
            return self._db.execute("UPDATE chats SET project_id = ? WHERE id = ?", (project, chat_id)).rowcount > 0

    # ------------------------------------------------------------------ reading

    def projects(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, name, folder, instructions FROM projects").fetchall()
        return sorted((dict(row) for row in rows), key=lambda p: (_fold(p["name"]), p["id"]))

    def project(self, number: int | None) -> dict | None:
        return next((p for p in self.projects() if p["id"] == number), None)

    def chats(self) -> list[dict]:
        """Pinned first, then the most recently used."""
        with self._lock:
            rows = self._db.execute("SELECT id, title, pinned, updated, project_id FROM chats "
                                    "ORDER BY pinned DESC, updated DESC, id DESC").fetchall()
        return [{"id": r["id"], "title": r["title"], "pinned": bool(r["pinned"]), "updated": r["updated"],
                 "project": r["project_id"]}
                for r in rows]

    def search(self, query: str, limit: int = 50) -> list[dict]:
        """
        Chats in which every word appears, in the title or in any message, most recent first.
        Matching ignores case for Turkish letters too (SQLite's own LIKE folds only A-Z), so it
        reads the folded copy each message is stored with, and titles folded as they are read.
        """
        words = [w for w in _fold(query).split() if w]
        if not words:
            return self.chats()
        has_word = ("(instr(fold(c.title), ?) > 0 OR EXISTS (SELECT 1 FROM messages m "
                    "WHERE m.chat_id = c.id AND instr(m.folded, ?) > 0))")
        sql = ("SELECT c.id, c.title, c.pinned, c.updated, c.project_id FROM chats c WHERE "
               + " AND ".join([has_word] * len(words))
               + " ORDER BY c.pinned DESC, c.updated DESC, c.id DESC LIMIT ?")
        params = [w for word in words for w in (word, word)] + [max(1, int(limit))]
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        return [{"id": r["id"], "title": r["title"], "pinned": bool(r["pinned"]), "updated": r["updated"],
                 "project": r["project_id"]}
                for r in rows]

    def exists(self, chat_id: int) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone() is not None

    def chat(self, chat_id: int) -> dict | None:
        """A chat's title and when it began, or None when it no longer exists."""
        with self._lock:
            row = self._db.execute("SELECT title, created, project_id AS project FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return dict(row) if row is not None else None

    def messages(self, chat_id: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT role, text, via, status, files FROM messages WHERE chat_id = ? ORDER BY id",
                                    (chat_id,)).fetchall()
        found = []
        for row in rows:
            message = dict(row)
            files = message.pop("files")
            if files:
                message["files"] = json.loads(files)
            found.append(message)
        return found

    def close(self) -> None:
        with self._lock:
            self._db.close()
