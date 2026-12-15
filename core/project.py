"""
A project: a name, a folder and the user's own instructions, for the chats that belong to it.

While a chat of a project is open, the folder is where a relative path, a command and a download
go (config.set_project_folder), and the model is told about it with every message. The names at
the top of the folder are given too, but never what is in a file: a README can say anything, and
only what the user wrote in the project's instructions is an instruction.

Where projects are kept is ui/history.py. Pure Python with the standard library.
"""

from __future__ import annotations

from pathlib import Path

from core.memory import clean

NAME_CHARS = 60
INSTRUCTION_CHARS = 2000     # about 650 tokens of the 8k context, with every message
NAMES_SHOWN = 30

# Why a project was not saved.
NO_NAME, LONG, NO_FOLDER, GONE = "name", "long", "folder", "gone"


class ProjectProblem(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def check(name: object, folder: object, instructions: object) -> tuple[str, str, str]:
    """What will be saved, or ProjectProblem. The folder may be left out; a named one must exist."""
    name = clean(name)[:NAME_CHARS].strip()
    if not name:
        raise ProjectProblem(NO_NAME)
    lines = [clean(line) for line in str(instructions or "").splitlines()]
    text = "\n".join(lines).strip()
    if len(text) > INSTRUCTION_CHARS:
        raise ProjectProblem(LONG)
    folder = str(folder or "").strip()
    if folder:
        path = Path(folder)
        try:
            found = path.is_absolute() and path.is_dir()
        except (OSError, ValueError):
            found = False
        if not found:
            raise ProjectProblem(NO_FOLDER)
        folder = str(path)
    return name, folder, text


def _names(folder: Path) -> str:
    from core.files import SKIP_DIRS

    entries = sorted((p for p in folder.iterdir() if p.name not in SKIP_DIRS),
                     key=lambda p: (not p.is_dir(), p.name.lower()))
    if not entries:
        return "It is empty."
    names = ", ".join(clean(p.name)[:80] + ("/" if p.is_dir() else "") for p in entries[:NAMES_SHOWN])
    more = len(entries) - NAMES_SHOWN
    return f"At its top: {names}" + (f" (and {more} more)." if more > 0 else ".")


def statement(project: dict | None) -> str:
    """The part of the system prompt about the open project; "" when there is none."""
    if not project:
        return ""
    lines = [f"This chat belongs to the user's project '{project['name']}'."]
    if project["folder"]:
        folder = Path(project["folder"])
        where = folder.as_posix()
        try:
            names = _names(folder)
        except OSError:
            lines.append(f"Its folder, {where}, is not there now: say so when a file of it is needed.")
        else:
            lines.append(
                f"Its folder is {where}. 'The project', 'this folder' and a file named without a place mean this "
                f"folder. In this chat a relative path means a path in it ('src/app.py'), commands run in it, and "
                f"new files and downloads go into it. {names} These are only names: read a file before you say "
                "what is in it.")
    if project["instructions"]:
        lines.append("The user's instructions for this project, to follow in every reply:\n" + project["instructions"])
    return "\n".join(lines)
