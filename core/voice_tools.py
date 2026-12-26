"""
Which tools Halcyon may use when the instruction arrives by voice.

The full set in ``tools.py`` includes writing files, deleting files and running
shell commands. Those stay out of the voice path for now, and not because they
are hard to wire in — they are already wired for ``agent.py``. The reason is
that their safety depends on ``get_user_approval``, which falls back to
``input()`` on the terminal when no GUI callback is registered. In a voice
session nobody is watching the terminal: the prompt would block the loop in
silence, and a mis-heard sentence could reach a destructive tool with an
approval nobody consciously gave.

So the voice path gets the tools whose worst outcome is a wrong answer, and the
mutating ones are gated behind the approval/policy layer (Phase 3), where the
confirmation is spoken and has to be answered out loud.
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path
from typing import Any

# Read-only or otherwise non-destructive. A bad call here wastes a turn; it
# does not change anything on the machine.
VOICE_SAFE_TOOLS = (
    "list_directory",
    "read_file",
    "search_files",
    "get_system_stats",
    "search_web",
    "fetch_webpage",
)

# Present in tools.py, deliberately withheld from voice until Phase 3.
VOICE_GATED_TOOLS = (
    "execute_terminal_command",
    "write_file",
    "append_to_file",
    "delete_file",
    "download_file",
    "extract_archive",
    "browse_website_interactive",
)


# The gated tools a front end may switch on because it asks the user before each call
# (core/approval.py CONFIRMED_TOOLS; repeated here so this module imports nothing heavy).
CONFIRMED = ("write_file", "append_to_file", "delete_file", "execute_terminal_command",
             "download_file", "extract_archive")


# How each tool is described to the model when it explains what it can and
# cannot do. Generated into the system prompt from the tools actually enabled,
# so the description cannot drift from the truth when a tool is switched on.
ABILITY = {
    "list_directory": "list what is inside a folder",
    "read_file": "read files, including PDF and Word documents",
    "search_files": "search inside files and folders",
    "get_system_stats": "report hardware statistics such as temperatures, load, memory and battery",
    "search_web": "search the web",
    "fetch_webpage": "read a web page",
    "execute_terminal_command": "run commands or programs",
    "write_file": "create or overwrite files",
    "append_to_file": "edit files",
    "delete_file": "delete files",
    "download_file": "download files",
    "extract_archive": "extract archives",
    "browse_website_interactive": "control a web browser",
    "remember": "remember facts about the user between conversations",
    "forget": "forget them again",
}


def capability_statement(tools: list[Any]) -> str:
    """
    The part of the system prompt that tells the model what it can and cannot do.

    Built from the enabled tools rather than written by hand: in a live session
    the model said "let me attempt" creating a folder, called an unrelated web
    search, then said it could not - it had never been told which actions were
    switched off, or why.
    """
    enabled = [t.name for t in tools]
    can = [ABILITY[name] for name in enabled if name in ABILITY]
    cannot = [ABILITY[name] for name in VOICE_GATED_TOOLS if name not in enabled]
    if "write_file" not in enabled:
        cannot.append("create folders")

    lines = []
    if can:
        lines.append("What you can do, using your tools: " + "; ".join(can) + ". "
                     "Call a tool only when the request needs it. Reading, listing, searching and checking the "
                     "system never need permission: when the request needs them, call the tool at once, and never "
                     "ask \"shall I check?\" (\"kontrol edeyim mi?\"). For a change, do not ask in your reply either: "
                     "the user is asked before it happens, and asking twice tires them.")
    else:
        lines.append("You have no tools in this conversation.")
    if any(name in enabled for name in ("write_file", "append_to_file", "delete_file")):
        # The window asks; a question in the reply as well would ask twice, and a "yes" typed in
        # answer to it would not be the confirmation the tool waits for.
        # Not "on the screen": the terminal's --unsafe-tools asks on the terminal (found in review).
        lines.append("Creating, changing and deleting files asks the user before anything "
                     "changes. When the user asks for such a change, call the tool directly: do not ask "
                     "for permission in your reply. Say a change is made only after the tool reports "
                     "success; if the user declined, say so in one sentence and do not try again. "
                     # Measured: in Turkish the 9B model said "Dosyayı oluşturdum." without calling
                     # anything; naming the words and the tools took deleting from 1 in 5 to 5 in 5.
                     "In any language: to create or replace a file, call write_file; to add to a file, "
                     "call append_to_file; to delete a file, call delete_file. In Turkish, \"oluştur\", "
                     "\"yaz\", \"kaydet\", \"ekle\" and \"sil\" about a file are these requests. Your "
                     "first output for such a request is the tool call.")
    if "execute_terminal_command" in enabled:
        import sys
        shell = "PowerShell on Windows" if sys.platform == "win32" else "sh"
        lines.append("To run a command or a program (a version check, a script, a build, a list of running "
                     f"processes), call execute_terminal_command. Commands run in {shell}, in the workspace "
                     "folder, for at most a minute, and the user reads and allows each one first, so call "
                     "the tool directly with one exact command. Do not use commands to create, "
                     "change or delete files: the file tools do that. Report only what the command's output "
                     "says; if the user declined, say so in one sentence and do not try again."
                     # Measured: asked for the processes using the most memory, the 9B model piped
                     # tasklist into PowerShell cmdlets, which fails, in 3 of 3 turns.
                     + (" Write short PowerShell with its own cmdlets (Get-Process, Get-ChildItem, "
                        "Get-Command), not tasklist or other cmd tools." if sys.platform == "win32" else ""))
    if "download_file" in enabled:
        lines.append("To save a file from the internet (a document, an image, an archive), call download_file "
                     "with its exact address. It goes into the workspace folder as a new file, at most 100 MB, "
                     "and the user allows each download first, so call it directly. Only public web addresses "
                     "work. To read a web page, use fetch_webpage instead."
                     # Measured: asked in Turkish "Şu dosyayı indir: <address>", the 9B model called
                     # download_file in 2 of 5 turns and said "işlemi başlatıyorum" in the others.
                     " In Turkish, \"indir\" about a file or an address is this request, and \"aç\" about an "
                     "archive is extract_archive. Your first output for such a request is the tool call.")
    if "extract_archive" in enabled:
        lines.append("To open a ZIP, TAR or 7z archive, call extract_archive. It unpacks into a new folder in the "
                     "workspace, and the user allows it first after seeing the list of files, so call it directly. "
                     "Report the folder and the files the tool names, nothing else.")
    if "remember" in enabled:
        lines.append("When the user asks you to remember something, call remember with that fact; when they ask you to "
                     "forget one, call forget with its number. The user is asked before either, so call it "
                     "directly. Do not remember anything the user did not ask you to. Nothing is remembered "
                     "for later unless the tool reports it.")
    if cannot:
        lines.append("What you cannot do yet: " + "; ".join(cannot) + ". These are switched off: nothing here can ask the user before them. "
                     "When asked for one, say in one "
                     "sentence that you cannot do it yet, and offer the closest thing you can do. Never ask the user to confirm: it cannot be done at all yet.")
    return "\n".join(lines)


def environment_statement(home: Path | None = None) -> str:
    """
    Where things are on this computer, as a few lines for the system prompt.

    A spoken "what is on my desktop?" has to become a real path. The file tools
    take absolute paths (a relative one means the assistant's own workspace
    folder), and the model cannot know the user's name or whether the desktop
    has been redirected to a cloud folder, so it guessed and reported that a
    folder sitting on the desktop did not exist.
    """
    home = home or Path.home()
    found = []
    for label, candidates in (
        ("Desktop", (home / "Desktop", home / "OneDrive" / "Desktop")),
        ("Documents", (home / "Documents", home / "OneDrive" / "Documents")),
        ("Downloads", (home / "Downloads",)),
    ):
        folder = next((c for c in candidates if c.is_dir()), None)
        if folder is not None:
            found.append(f"{label} = {folder.as_posix()}")
    known = ("; ".join(found) + ".") if found else "none found."
    return (
        f"Environment: {platform.system()}. The user's home folder is {home.as_posix()}. "
        f"Known folders: {known} "
        "The file tools need full paths: a relative path means the assistant's own workspace "
        "folder, not the user's files. For 'my desktop' use the Desktop path; a folder the user "
        "names on the desktop is inside it. If you are unsure where something is, list the "
        "parent folder first instead of guessing. Any path the user gives you can be read, temporary "
        "folders included: never say a path is out of reach without trying the tool. Paths are for the tools only: when you "
        "answer, say folders in words ('your desktop', 'the Projects folder'), never read "
        "out a full path or put one in backticks."
    )


def get_voice_tools(include_gated: bool = False, confirmed: bool = False) -> list[Any]:
    """
    Return the tool objects Halcyon may call from a spoken instruction. `confirmed` adds the file
    tools that change something, for a front end that asks the user before each one runs (the
    window, core/approval.py).
    """
    from core.approval import CONFIRMED_TOOLS
    from tools import get_all_tools

    allowed = set(VOICE_SAFE_TOOLS)
    if confirmed:
        allowed |= set(CONFIRMED_TOOLS)
    if include_gated:
        allowed |= set(VOICE_GATED_TOOLS)
    return [t for t in get_all_tools() if t.name in allowed]


def describe_voice_tools(include_gated: bool = False) -> str:
    names = [t.name for t in get_voice_tools(include_gated)]
    line = f"{len(names)} tools: {', '.join(names)}"
    if not include_gated:
        line += f"\n      (disabled until the confirmation layer exists: {', '.join(VOICE_GATED_TOOLS)})"
    return line


if __name__ == "__main__":
    print(describe_voice_tools())
