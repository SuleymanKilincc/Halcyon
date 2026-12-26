"""
The Halcyon window: the page in ui/web, drawn by the system's web view, talking to a Session.

    python -m ui                 # the assistant, in a window
    python -m ui --demo          # the window with sample messages and no model (for design work)

pywebview draws the page with the web view Windows already has (Edge WebView2) and lets the page
call the Python methods of `Bridge` as `window.pywebview.api.<name>()`. Events go the other way
by running `window.halcyon.receive(<json>)` in the page. Nothing here opens the microphone: only
the page's microphone button does, through Bridge.mic.
"""

from __future__ import annotations

import argparse
import json
import stat
import sys
import threading
from dataclasses import asdict
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
__version__ = "0.4.0"
ICON = Path(__file__).resolve().parent / "halcyon.ico"
# The taskbar groups windows by this name. Without one of its own the window is python.exe's,
# and Windows shows Python's icon on the taskbar instead of Halcyon's.
APP_ID = "Halcyon.Halcyon"


def own_taskbar_entry() -> None:
    """Give this process its own taskbar entry (Windows only; elsewhere nothing to do)."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass


# The page's own background in each theme (--bg in ui/web/style.css), and the words on it.
LIGHT_BACK, DARK_BACK = "#eef3f8", "#0b0c0f"
LIGHT_WORDS, DARK_WORDS = "#15202b", "#f1f3f6"


def system_dark() -> bool:
    """Whether Windows is set to dark apps. Only for the moment before the page draws itself."""
    if sys.platform != "win32":
        return True
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


THEME_FILE = "theme.txt"


def remember_theme(folder: str, dark: bool, chosen: bool) -> None:
    """
    Keep a theme picked in the window where the next start can read it: the page's own storage is out
    of reach until the page is there. Following Windows leaves no file, as Windows may have changed.
    """
    if not folder:
        return
    path = Path(folder) / THEME_FILE
    try:
        if chosen:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("dark" if dark else "light", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass                # only the first moment of the next start depends on it


def starts_dark(folder: str) -> bool:
    """The theme to open the window in: the one picked in it, else the one Windows is set to."""
    try:
        said = (Path(folder) / THEME_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        said = ""
    return said == "dark" if said in ("dark", "light") else system_dark()


def colour_title_bar(window, dark: bool, set_attribute=None) -> bool:  # noqa: ANN001
    """
    Give the title bar the page's own background, so the two read as one surface. Windows 11 takes
    the colours; Windows 10 only light or dark, and refuses the rest without harm.
    """
    if set_attribute is None:
        if sys.platform != "win32":
            return False
        import ctypes

        def set_attribute(handle: int, name: int, value: int) -> None:
            number = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(handle), name, ctypes.byref(number), 4)

    def colour(name: str) -> int:          # "#rrggbb" to the 0x00bbggrr Windows wants
        return int.from_bytes(bytes.fromhex(name[1:]), "little")

    try:
        handle = int(window.native.Handle.ToInt64())
        set_attribute(handle, 20, int(dark))                                     # DWMWA_USE_IMMERSIVE_DARK_MODE
        set_attribute(handle, 35, colour(DARK_BACK if dark else LIGHT_BACK))      # DWMWA_CAPTION_COLOR
        set_attribute(handle, 36, colour(DARK_WORDS if dark else LIGHT_WORDS))    # DWMWA_TEXT_COLOR
    except (AttributeError, OSError):      # no native window yet, or not Windows' own
        return False
    return True


class Bridge:
    """
    What the page may call. Kept small on purpose: every public attribute of this object is exposed to
    the page, and pywebview walks into them (a public `window` attribute made it walk the whole native
    window from the wrong thread). So the only public names are the page's calls and `emit`.
    """

    def __init__(self, language: str = "en", demo: bool = False, data_folder: str = "") -> None:
        self._language, self._demo, self._data_folder = language, demo, data_folder
        self._window = None
        self._session = None
        self._ready = threading.Event()
        self._pending: list[dict] = []
        self._lock = threading.Lock()

    def _attach(self, window, session) -> None:  # noqa: ANN001
        self._window, self._session = window, session

    # Called by the page ------------------------------------------------------

    def settings(self) -> dict:
        """What the page cannot read from its own address (see page_url): its language, and demo or not."""
        memory = self._session is not None and self._session.memory is not None
        return {"memory": memory, "language": self._language, "demo": self._demo, "data_folder": self._data_folder,
                "version": __version__, "address": self._address()}

    def _address(self) -> dict | None:
        """How the user is addressed (core/address.py), or None: not chosen yet, so the page asks."""
        from core import address

        chosen = address.load(self._data_folder) if self._data_folder else None
        return asdict(chosen) if chosen is not None else None

    def set_address(self, kind: str, name: str = "", lady: bool = False) -> bool:
        """The form of address picked on the first start or in the settings. False: it was not kept."""
        from core import address

        chosen = address.checked(kind, name, lady)
        if chosen is None:
            return False
        if self._session is not None:
            self._session.address = chosen
        return address.save(self._data_folder, chosen) if self._data_folder else False

    def set_theme(self, dark: bool, chosen: bool = False) -> bool:
        """The page is light or dark now, picked by the user or following Windows: the title bar follows it."""
        remember_theme(self._data_folder, dark is True, chosen is True)
        return colour_title_bar(self._window, dark is True) if self._window is not None else False

    def ready(self) -> bool:
        """The page has loaded and can draw events: send what came before it, in order."""
        with self._lock:
            # Drained under the lock, so an event emitted meanwhile waits and comes after these
            # rather than overtaking them (found in review).
            for event in self._pending:
                self._push(event)
            self._pending = []
            self._ready.set()
        return True

    def send(self, text: str, files: list | None = None, language: str = "") -> bool:
        """
        A typed message, and apart from it the paths attached to it (core/attachments.py). The
        page's language is for a message that is only files: there is no text to tell it from.
        """
        return self._session.send_text(text, files, language) if self._session else False

    def mic(self, on: bool) -> bool:
        if self._session is None:
            return False
        return self._session.mic_on() if on else self._session.mic_off()

    def set_wake_word(self, on: bool, language: str = "") -> bool:
        """Answer speech only after "Hey Halcyon". Never turns the microphone on."""
        return self._session.set_wake_word(on is True, str(language)) if self._session else False

    def answer(self, number: int, yes: bool, always: bool = False) -> bool:
        """The user's answer to a question about a change (core/approval.py); `always`: for this chat."""
        return bool(self._session and self._session.answer(number, yes is True, always is True))

    def set_attached(self, files: list) -> bool:
        return self._session.set_attached(files if isinstance(files, list) else []) if self._session else False

    def modes(self) -> list:
        """The modes this computer has, for the menu in the header."""
        return self._session.modes() if self._session else []

    def set_mode(self, key: str) -> bool:
        return self._session.set_mode(str(key)) if self._session else False

    def retry(self) -> bool:
        """Start the assistant again after it could not start."""
        return self._session.retry() if self._session else False

    def open_setup(self) -> bool:
        """Open Halcyon's own setup, which repairs what is missing and asks before it downloads."""
        return open_setup()

    def stop(self) -> bool:
        return self._session.stop() if self._session else False

    def open_link(self, url: str) -> bool:
        """A link in a reply, opened in the user's browser. Only web addresses: never a file or a script."""
        return open_in_browser(url)

    def chats(self) -> list:
        return self._session.chats() if self._session else []

    def search_chats(self, query: str) -> list:
        return self._session.search_chats(str(query or "")) if self._session else []

    def delete_all_chats(self) -> bool:
        return self._session.delete_all_chats() if self._session else False

    def open_data_folder(self) -> bool:
        """Show the folder the chats are kept in. Only that folder: the page cannot name another."""
        folder = self._data_folder
        if not folder or not Path(folder).is_dir():
            return False
        return show_folder(folder)

    def new_chat(self) -> bool:
        return self._session.new_chat() if self._session else False

    def open_chat(self, chat_id: int) -> bool:
        return self._session.open_chat(int(chat_id)) if self._session else False

    def rename_chat(self, chat_id: int, title: str) -> bool:
        return self._session.rename_chat(int(chat_id), str(title)) if self._session else False

    def pin_chat(self, chat_id: int, pinned: bool) -> bool:
        return self._session.pin_chat(int(chat_id), bool(pinned)) if self._session else False

    def delete_chat(self, chat_id: int) -> bool:
        return self._session.delete_chat(int(chat_id)) if self._session else False

    def export_chat(self, chat_id: int, language: str = "") -> dict:
        """
        Save a chat as a Markdown file where the user says, in the system's own dialog, which also
        asks before it replaces a file. The page names the chat, never the place.
        {"result": "saved" | "cancelled" | "failed", "name": the file}
        """
        made = self._session.export_chat(int(chat_id), language or self._language) if self._session else None
        if made is None or self._window is None:
            return {"result": "failed"}
        return save_text(self._window, *made)

    def open_project(self, number: int | None) -> bool:
        return self._session.open_project(None if number is None else int(number)) if self._session else False

    def save_project(self, number: int | None, name: str, folder: str, instructions: str) -> dict:
        """A project of the user's (core/project.py). number None makes a new one and opens it."""
        if self._session is None:
            return {"ok": False, "reason": "failed"}
        return self._session.save_project(None if number is None else int(number), name, folder, instructions)

    def move_chat(self, chat_id: int, project: int | None) -> bool:
        return self._session.move_chat(int(chat_id), None if project is None else int(project)) if self._session else False

    def delete_project(self, number: int) -> bool:
        return self._session.delete_project(int(number)) if self._session else False

    def pick_folder(self, start: str = "") -> str:
        """Choose a folder in the system's own dialog. "" when it was cancelled."""
        return choose_folder(self._window, str(start or "")) if self._window is not None else ""

    def approval_history(self) -> list:
        """What Halcyon asked before changing something, and the answers, for the settings."""
        return self._session.approval_history() if self._session else []

    def facts(self) -> list:
        """What the user asked to be remembered (core/memory.py), for the settings."""
        return self._session.facts() if self._session else []

    def add_fact(self, text: str) -> dict:
        return self._session.add_fact(str(text or "")) if self._session else {"ok": False, "reason": "off"}

    def delete_fact(self, number: int) -> bool:
        return self._session.delete_fact(int(number)) if self._session else False

    def delete_all_facts(self) -> bool:
        return self._session.delete_all_facts() if self._session else False

    def connections(self) -> dict:
        """The connected programs (core/mcp.py), for the settings."""
        return self._session.connections() if self._session else {"on": False, "text": "", "problem": "", "servers": []}

    def save_connections(self, text: str) -> dict:
        return self._session.save_connections(str(text or "")) if self._session else {"ok": False, "problem": "off"}

    # Called by the session -------------------------------------------------

    def emit(self, event: dict) -> None:
        with self._lock:
            if not self._ready.is_set():
                self._pending.append(event)
                return
            self._push(event)

    def _push(self, event: dict) -> None:
        if self._window is not None:
            self._window.evaluate_js(f"window.halcyon && window.halcyon.receive({json.dumps(event)})")


def open_in_browser(url: str, opener=None) -> bool:  # noqa: ANN001
    """
    Open an http(s) address in the default browser. A reply is text from a model, and a model can
    be made to write any link, so file:, javascript: and the rest are refused.
    """
    from urllib.parse import urlparse

    url = str(url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if opener is None:
        import webbrowser

        opener = webbrowser.open
    return bool(opener(url))


def show_folder(folder: str, platform: str | None = None, run=None) -> bool:  # noqa: ANN001
    """Open a folder in the system's file manager: Explorer, Finder, or xdg-open elsewhere."""
    platform = platform or sys.platform
    try:
        if platform == "win32":
            import os

            (run or os.startfile)(folder)  # noqa: S606 - a fixed folder of our own, not from the page
            return True
        if run is None:
            import subprocess

            run = subprocess.Popen
        run(["open" if platform == "darwin" else "xdg-open", folder])
        return True
    except OSError:
        return False     # no file manager to open it with (a bare Linux, for one)


def save_text(window, name: str, text: str) -> dict:  # noqa: ANN001 - webview.Window
    """Ask where to save `text`, with `name` filled in, and write it there."""
    import webview

    picked = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                       file_types=("Markdown (*.md)",))
    if not picked:
        return {"result": "cancelled"}
    path = Path(picked if isinstance(picked, str) else picked[0])
    try:
        path.write_text(text, encoding="utf-8")
    except OSError:          # a full disk, a folder that may not be written to
        return {"result": "failed"}
    return {"result": "saved", "name": path.name}


def choose_folder(window, start: str = "") -> str:  # noqa: ANN001 - webview.Window
    import webview

    picked = window.create_file_dialog(webview.FileDialog.FOLDER, directory=start if Path(start).is_dir() else "")
    if not picked:
        return ""
    return str(picked if isinstance(picked, str) else picked[0])


def open_setup(platform: str | None = None, run=None) -> bool:  # noqa: ANN001
    """install.bat beside the ui folder, in a window of its own. Windows only, like setup itself."""
    script = WEB.parent.parent / "install.bat"
    if (platform or sys.platform) != "win32" or not script.is_file():
        return False
    try:
        if run is None:
            import os

            run = os.startfile
        run(str(script))  # noqa: S606 - a fixed file of our own, not from the page
    except OSError:
        return False
    return True


DROP_CHECKED = 500     # entries of one drop that are looked at; the page keeps ATTACH_LIMIT of them


def _drop_entries(event: dict) -> list:
    return ((event or {}).get("dataTransfer") or {}).get("files") or []


def dropped_files(event: dict, checked: int = DROP_CHECKED) -> list[dict]:
    """
    The files of a drop on the window, with their full paths. The page itself only sees their
    names (a web page is not told where a dropped file lives); pywebview adds the path as
    `pywebviewFullPath`. What cannot be found is left out, and so is what is neither a file nor a
    folder: reading a named pipe would wait for ever.

    The limit of a message is the page's to apply, because only the page knows what is attached
    already: cut to ten here, a drop whose first ten were attached added nothing (found in review).
    """
    files = _drop_entries(event)[:checked]
    found: list[dict] = []
    seen: set[str] = set()
    for item in files:
        path = str((item or {}).get("pywebviewFullPath") or "")
        if not path or path in seen:
            continue
        seen.add(path)
        where = Path(path)
        try:
            status = where.stat()
        except (OSError, ValueError):
            continue
        folder = stat.S_ISDIR(status.st_mode)
        if not folder and not stat.S_ISREG(status.st_mode):
            continue
        size = 0 if folder else status.st_size
        found.append({"path": str(where), "name": where.name or str(where), "folder": folder, "size": size})
    return found


def watch_drops(window, emit) -> None:  # noqa: ANN001
    """
    Turn a file dropped on the window into an "attach" event for the page. Once per window.

    The page's own handlers keep the web view from opening the file in its place. Nothing is
    prevented here: this listener hears every drop, and preventing them all stopped dragged text
    from landing in the message box (found in review).
    """
    if getattr(window, "_halcyon_drops", False):
        return
    from webview.dom import DOMEventHandler

    window._halcyon_drops = True

    def dropped(event: dict) -> None:
        if _drop_entries(event):           # dragged text has none
            emit({"type": "attach", "files": dropped_files(event)})

    window.dom.document.events.drop += DOMEventHandler(dropped)


def system_language() -> str:
    """
    "tr" or "en": the first of the user's preferred languages (Windows Settings > Language).

    The web view's own language follows the Windows display language and regional format,
    which were both English on a machine whose user writes Turkish and put Turkish first in
    the language list: the window came up in English. The page can still be switched.
    """
    names: list[str] = []
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International\User Profile") as key:
                names = list(winreg.QueryValueEx(key, "Languages")[0])
        except OSError:
            names = []
    if not names:
        import locale

        names = [locale.getlocale()[0] or ""]
    first = (names[0] if names else "").lower()
    return "tr" if first.startswith(("tr", "turkish")) else "en"


def page_url() -> str:
    """
    The page, as a file address with nothing after it. WebView2 reads a query string as part of the
    file name: index.html?demo=1 opened "File not found", so `--demo` never worked in the window.
    The page asks the bridge for its settings instead (Bridge.settings).
    """
    return (WEB / "index.html").as_uri()


def open_memory():  # noqa: ANN201
    """What is remembered between chats, beside them; (None, why) when its file cannot be opened."""
    import sqlite3

    from core.memory import Memory
    from ui.history import default_path

    try:
        return Memory(default_path().parent / "memory.db"), None
    except (OSError, sqlite3.Error) as exc:
        return None, f"What Halcyon remembers could not be opened, so it works without it: {exc}"


def open_history():  # noqa: ANN201
    """
    The saved chats, or None and the reason. A folder that cannot be written or a damaged file
    must not keep the window from opening (found in review): the session runs, unsaved.
    """
    from ui.history import History

    try:
        return History(), None
    except Exception as exc:  # noqa: BLE001
        return None, f"Chats cannot be saved this time: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true", help="sample messages, no model")
    parser.add_argument("--debug", action="store_true", help="allow the web view's developer tools")
    parser.add_argument("--no-history", action="store_true", help="keep no conversations on disk")
    args = parser.parse_args()

    import webview

    from functools import partial

    import config
    from core import address
    from core.approval import AuditLog
    from core.mcp import Connections
    from ui.history import default_path
    from ui.session import Session, build_assistant

    own_taskbar_entry()
    bridge = Bridge(language=system_language(), demo=args.demo, data_folder=str(default_path().parent))
    history, problem = (None, None) if args.demo or args.no_history else open_history()
    memory, forgetful = (None, None) if args.demo or args.no_history else open_memory()
    for said in filter(None, (problem, forgetful)):
        bridge.emit({"type": "error", "message": said})       # shown once the page is ready
    # text_select: pywebview turns selecting text off by default, so nothing could be copied.
    dark = starts_dark(str(default_path().parent))
    window = webview.create_window("Halcyon", page_url(), js_api=bridge,
                                   width=1180, height=760, min_size=(420, 480), background_color=DARK_BACK if dark else LIGHT_BACK,
                                   text_select=True)
    # The file tools that change something ask on the screen first, and each question, answer and
    # result goes to audit.jsonl beside the chats (core/approval.py).
    # With --no-history the record is kept in memory only, so nothing about the files is left on disk.
    audit = AuditLog(default_path().parent / "audit.jsonl", keep=not args.no_history)
    session = None if args.demo else Session(bridge.emit, build=partial(build_assistant, confirmed=True, memory=memory),
                                             history=history, audit=audit, memory=memory,
                                             connections=Connections(default_path().parent / "mcp.json",
                                                                     folder=Path(config.WORKSPACE_DIR)))
    if session is not None:
        session.address = address.load(default_path().parent) or address.Address()
    bridge._attach(window, session)
    window.events.shown += lambda: colour_title_bar(window, dark)      # before the page is there to say it
    # A file dropped on the window is attached to the next message, by its full path. The demo's
    # page takes drops by itself, and nothing there would ever collect these events.
    if not args.demo:
        window.events.loaded += lambda: watch_drops(window, bridge.emit)
    if session is not None:
        session.start()
    try:
        # Not private: pywebview's default forgets the page's storage when the window closes, so
        # the TR/EN choice and the folded chat list were lost on every restart (found in review).
        # icon: pywebview documents it for GTK and Qt only, but its Windows form uses it too (6.2).
        webview.start(debug=args.debug, private_mode=False, storage_path=str(default_path().parent / "webview"),
                      icon=str(ICON))
    finally:
        if session is not None:
            session.close()
        if history is not None:
            history.close()
        if memory is not None:
            memory.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
