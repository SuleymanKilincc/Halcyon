"""
Extracting an archive the user allowed, safely.

`tools.extract_archive` first makes a private copy of the archive (`snapshot`), so what the card
shows is what is extracted, even if the file changes while the card is open. It reads the copy's
list of files without writing anything, and the window shows it: how many files, how large, the
first names, and the new folder they go into. Then this module extracts the same copy:

- only from this computer: a network path, a mapped network drive or a path through a link is
  refused before the file is touched, so a card cannot make Windows contact a file share;
- only into a new folder in the workspace, never over anything that exists;
- refusing what an archive must not do: a name that climbs out of the folder ("../", "C:\\",
  "/etc"), links and other special files, names Windows cannot hold, two entries that would land
  on the same file, and more than `LIMIT_FILES` files or `LIMIT_BYTES` bytes. The list is read
  with those limits as it goes, and the size is counted again as the bytes are written, not taken
  from the archive's own header, so an archive that lies about its size (a "zip bomb") stops at
  the limit. Every file, 7z ones too, is written by this module, never by the archive library;
- into a hidden folder first, given its name only when everything is out, so a stopped or failed
  extraction leaves nothing half done;
- stoppable with the window's stop button, between any two files and within one.

ZIP, TAR (also .tar.gz, .tgz, .tar.bz2, .tar.xz) and 7z. Encrypted archives are refused: there is
no way to ask for the password yet.
"""

from __future__ import annotations

import os
import shutil
import stat
import tarfile
import tempfile
import threading
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.approval import visible

LIMIT_FILES = 10_000
LIMIT_BYTES = 1024 ** 3                 # 1 GB unpacked, and the largest archive copied
SHOWN_NAMES = 15                        # names on the card
_CHUNK = 1024 * 1024

_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_REPARSE_POINT = 0x400                  # FILE_ATTRIBUTE_REPARSE_POINT
_NAME_SURROGATE = 0x20000000            # a reparse tag that points elsewhere: a link or a junction
_DRIVE_REMOTE = 4


@dataclass(frozen=True)
class Member:
    name: str          # relative, with "/" between parts, without "." parts
    size: int          # as the archive says; checked again while writing
    folder: bool = False


class _Stopped(Exception):
    pass


def kind_of(archive: Path) -> str:
    """"zip", "tar", "7z" or "" (by the name)."""
    name = archive.name.lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        return "tar"
    if name.endswith(".7z"):
        return "7z"
    return ""


# ------------------------------------------------------------------ where the archive is

def local_refusal(path: Path) -> str:
    """Why the archive is not read at all, or "": it must be on this computer (found in review).

    On Windows, opening `\\\\server\\share\\x.zip` (or a file on a mapped network drive, or through a
    link to one) contacts that computer under the user's account, before any card. This looks at
    the path's text and at each folder on the way, without following any of them.
    """
    if os.name != "nt":
        return ""
    text = str(path)
    if text.startswith(("\\\\", "//")):
        return "it is on a network path or a device path, not on this computer"
    drive = os.path.splitdrive(text)[0]
    if drive:
        try:
            import ctypes

            if ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == _DRIVE_REMOTE:
                return f"it is on a network drive ({drive}), not on this computer"
        except (OSError, AttributeError):
            pass
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            info = os.lstat(current)
        except OSError:
            return ""                     # not there: "not found" comes next
        if getattr(info, "st_file_attributes", 0) & _REPARSE_POINT and \
                getattr(info, "st_reparse_tag", 0) & _NAME_SURROGATE:
            return f"its path goes through a link ({visible(current)})"
    return ""


def snapshot(source: Path) -> Path:
    """A private copy of the archive, the one that is shown and then extracted (found in review:
    the file itself could be swapped while the card is open). Raises ValueError when too large."""
    size = source.stat().st_size
    if size > LIMIT_BYTES:
        raise ValueError(f"the archive is {_size(size)}, more than {_size(LIMIT_BYTES)}")
    folder = Path(tempfile.mkdtemp(prefix="halcyon-archive-"))        # owner only
    copy = folder / ("archive" + _suffix(source))
    try:
        with open(source, "rb") as src, open(copy, "xb") as out:
            copied = 0
            while True:
                chunk = src.read(_CHUNK)
                if not chunk:
                    break
                copied += len(chunk)
                if copied > LIMIT_BYTES:
                    raise ValueError(f"the archive is more than {_size(LIMIT_BYTES)}")
                out.write(chunk)
    except BaseException:
        discard(copy)
        raise
    return copy


def discard(copy: Path) -> None:
    shutil.rmtree(copy.parent, ignore_errors=True)


def _suffix(source: Path) -> str:
    name = source.name.lower()
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".tbz2", ".txz", ".tar", ".zip", ".7z"):
        if name.endswith(suffix):
            return suffix
    return ""


# ------------------------------------------------------------------ names

def _parts(name: str) -> list[str]:
    return [part for part in name.split("/") if part not in ("", ".")]


def _canonical(name: str) -> str:
    """Where a name lands: "./a//b" and "a/b" are the same file."""
    return "/".join(_parts(name))


def _key(name: str) -> str:
    """The same file to Windows and macOS: case and Unicode form do not tell names apart."""
    return unicodedata.normalize("NFC", _canonical(name)).casefold()


def _bad_name(name: str) -> str:
    """Why a member's name cannot be written inside the folder, or ""."""
    if not name or not name.strip("/"):
        return "a file without a name"
    for char in name:
        if unicodedata.category(char) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp"):
            return f"a name with a hidden character (U+{ord(char):04X})"
    if name.startswith("/") or ":" in name:
        return f"a name outside the folder ({name})"
    if "\\" in name:
        # A separator on Windows, not in a TAR: checked as Windows would read it (found in review).
        return f"a name with a backslash, which Windows reads as a folder ({name})"
    for part in _parts(name):
        if part == "..":
            return f"a name that climbs out of the folder ({name})"
        if part.split(".")[0].upper() in _DEVICES or part != part.rstrip(" ."):
            return f"a name Windows cannot hold ({name})"
        if any(char in part for char in '<>"|?*'):
            return f"a name Windows cannot hold ({name})"
    return ""


# ------------------------------------------------------------------ the list

class _Listing:
    """The list as it is read, stopped at the limits and by the stop button (found in review:
    a small .tar.gz could make the full list of millions of entries before any card)."""

    def __init__(self, cancelled: Callable[[], bool] | None) -> None:
        self.members: list[Member] = []
        self.total = 0
        self.cancelled = cancelled

    def add(self, name: str, size: int, folder: bool) -> None:
        if self.cancelled is not None and self.cancelled():
            raise _Stopped
        reason = _bad_name(name)
        if reason:
            raise ValueError(f"it holds {reason}")
        canonical = _canonical(name)
        if folder and not canonical:
            return                        # "./": the folder itself
        self.members.append(Member(canonical, max(0, int(size or 0)), folder))
        if len(self.members) > LIMIT_FILES:
            raise ValueError(f"it holds more than {LIMIT_FILES} files")
        self.total += max(0, int(size or 0))
        if self.total > LIMIT_BYTES:
            raise ValueError(f"it unpacks to more than {_size(LIMIT_BYTES)}")


def _seven_kind(entry) -> str:  # noqa: ANN001 - a py7zr ArchiveFile
    """"folder", "file", or why it is refused."""
    if entry.is_symlink or entry.is_junction:
        return f"a link ({entry.filename})"
    properties = entry.file_properties()
    if (properties.get("attributes") or 0) & _REPARSE_POINT:
        return f"a link ({entry.filename})"           # a Windows reparse point of any kind (found in review)
    if entry.is_directory:
        return "folder"
    mode = properties.get("posix_mode")
    if entry.is_socket or (mode is not None and not stat.S_ISREG(mode) and stat.S_IFMT(mode)):
        return f"a device or another special file ({entry.filename})"
    return "file"


def _members(archive: Path, kind: str, cancelled: Callable[[], bool] | None = None) -> list[Member]:
    """The archive's list of files. Raises ValueError for what cannot be extracted safely."""
    listing = _Listing(cancelled)
    if kind == "zip":
        with zipfile.ZipFile(archive) as zipped:
            for info in zipped.infolist():
                if info.flag_bits & 0x1:
                    raise ValueError("it is encrypted")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    raise ValueError(f"it holds a link ({visible(info.filename)})")
                if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError(f"it holds a device or another special file ({visible(info.filename)})")
                listing.add(info.filename.replace("\\", "/"), info.file_size, info.is_dir())
    elif kind == "tar":
        with tarfile.open(archive) as tarred:
            for info in tarred:           # one header at a time, not the whole list first
                if info.issym() or info.islnk():
                    raise ValueError(f"it holds a link ({visible(info.name)})")
                if not (info.isfile() or info.isdir()):
                    raise ValueError(f"it holds a device or another special file ({visible(info.name)})")
                listing.add(info.name, info.size, info.isdir())
    elif kind == "7z":
        import py7zr

        with py7zr.SevenZipFile(archive) as seven:
            if seven.needs_password():
                raise ValueError("it is encrypted")
            for entry in seven.files:
                what = _seven_kind(entry)
                if what not in ("file", "folder"):
                    raise ValueError(f"it holds {visible(what)}")
                listing.add(entry.filename.replace("\\", "/"), int(entry.uncompressed or 0), what == "folder")
    else:
        raise ValueError("it is not a ZIP, TAR or 7z archive")
    return listing.members


def _collision(members: list[Member]) -> str:
    """Two entries that would land on one file, or a file where a folder must be (found in review)."""
    files: set[str] = set()
    folders: set[str] = set()
    for member in members:
        key = _key(member.name)
        parts = key.split("/")
        parents = {"/".join(parts[:i]) for i in range(1, len(parts))}
        clash = next((parent for parent in parents if parent in files), None)
        if clash is not None:
            return f"a file and a folder with the same name ({clash})"
        if member.folder:
            if key in files:
                return f"a file and a folder with the same name ({member.name})"
            folders.add(key)
        else:
            if key in files:
                return f"the same name twice ({member.name})"
            if key in folders:
                return f"a file and a folder with the same name ({member.name})"
            files.add(key)
        folders.update(parents)
    return ""


def inspect(archive: Path, cancelled: Callable[[], bool] | None = None) -> tuple[list[Member], str]:
    """The archive's files, and why it cannot be extracted ("" when it can). Writes nothing.

    A stop while reading is the reason "it was stopped by the user".
    """
    kind = kind_of(archive)
    try:
        members = _members(archive, kind, cancelled)
    except _Stopped:
        return [], "it was stopped by the user"
    except ValueError as exc:
        return [], str(exc)
    except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError) as exc:
        return [], f"it cannot be read as an archive ({type(exc).__name__})"
    except Exception as exc:  # noqa: BLE001 - py7zr raises its own kinds
        return [], f"it cannot be read as an archive ({type(exc).__name__})"
    clash = _collision(members)
    if clash:
        return members, f"it holds {visible(clash)}"
    return members, ""


def destination_for(archive: Path, workspace: Path, extract_to: str = "") -> Path:
    """A new folder in the workspace: the name asked for or the archive's, with " (2)" if it is taken."""
    base = Path(extract_to).name if extract_to else archive.name
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".tbz2", ".txz", ".tar", ".zip", ".7z"):
        if base.lower().endswith(suffix) and len(base) > len(suffix):
            base = base[: -len(suffix)]
            break
    # Only characters a folder name can hold, none hidden: the card shows exactly this name.
    base = "".join(char for char in base if not (unicodedata.category(char).startswith(("C", "Z")) and char != " ")
                   and char not in '<>:"|?*\\/')
    base = base.strip(" .") or "archive"
    if base.split(".")[0].upper() in _DEVICES:
        base = "_" + base
    candidate, number = workspace / base, 2
    while candidate.exists():
        candidate = workspace / f"{base} ({number})"
        number += 1
    return candidate


def _size(count: int) -> str:
    if count < 1024:
        return f"{count} bytes"
    if count < 1024 ** 2:
        return f"{count / 1024:.1f} KB"
    if count < 1024 ** 3:
        return f"{count / 1024 ** 2:.1f} MB"
    return f"{count / 1024 ** 3:.2f} GB"


def details_of(archive: Path, destination: Path, members: list[Member]) -> str:
    """The question's text. "Path:" is the new folder: the broker checks it like any target.

    Every field is shown with its hidden characters visible, so no name can add a line that passes
    for "Path:" (found in review).
    """
    files = [member for member in members if not member.folder]
    names = "\n".join(f"  {visible(member.name)}" for member in files[:SHOWN_NAMES])
    more = f"\n  ... and {len(files) - SHOWN_NAMES} more" if len(files) > SHOWN_NAMES else ""
    return (f"Archive: {visible(archive)}\nPath: {visible(destination)}\n"
            f"Files: {len(files)} ({_size(sum(member.size for member in files))} unpacked)\n"
            f"First files:\n{names}{more}")


# ------------------------------------------------------------------ writing

class _Budget:
    """Counts what is really written, whatever the archive says, and looks at the stop button."""

    def __init__(self, cancelled: Callable[[], bool] | None) -> None:
        self.written = 0
        self.files = 0
        self.cancelled = cancelled
        self._lock = threading.Lock()     # py7zr may write two files at once

    def check(self) -> None:
        if self.cancelled is not None and self.cancelled():
            raise _Stopped

    def count(self, size: int) -> None:
        self.check()
        with self._lock:
            self.written += size
            if self.written > LIMIT_BYTES:
                raise ValueError(f"it unpacked to more than {_size(LIMIT_BYTES)}, more than it said")

    def new_file(self) -> None:
        self.check()
        with self._lock:
            self.files += 1
            if self.files > LIMIT_FILES:
                raise ValueError(f"it holds more than {LIMIT_FILES} files")

    def copy(self, source, target: Path) -> None:  # noqa: ANN001 - a binary file object
        self.new_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as out:
            while True:
                self.check()
                chunk = source.read(_CHUNK)
                if not chunk:
                    break
                self.count(len(chunk))
                out.write(chunk)


def _inside(root: Path, name: str) -> Path:
    canonical = _canonical(name)
    target = (root / canonical).resolve() if canonical else root
    if target != root and root not in target.parents:
        raise ValueError(f"it holds a name outside the folder ({visible(name)})")
    return target


def _seven_writer(root: Path, budget: _Budget):  # noqa: ANN202 - py7zr is imported only here
    """py7zr hands each file's bytes to us: the size is counted and the stop button looked at as
    they come, and nothing but a plain file is ever made (found in review)."""
    from py7zr.io import Py7zIO, WriterFactory

    class Writer(Py7zIO):
        def __init__(self, target: Path) -> None:
            budget.new_file()
            target.parent.mkdir(parents=True, exist_ok=True)
            self._out = open(target, "xb")
            self._size = 0

        def write(self, data) -> int:  # noqa: ANN001
            budget.count(len(data))
            self._out.write(data)
            self._size += len(data)
            return len(data)

        def read(self, size=None) -> bytes:  # noqa: ANN001
            return b""

        def seek(self, offset: int, whence: int = 0) -> int:
            return self._out.seek(offset, whence)

        def flush(self) -> None:
            self._out.flush()

        def size(self) -> int:
            return self._size

        def close(self) -> None:
            self._out.close()

    class Factory(WriterFactory):
        def __init__(self) -> None:
            self.writers: list[Writer] = []

        def create(self, filename: str) -> Py7zIO:
            try:
                name = Path(filename).relative_to(root).as_posix()
            except ValueError:
                raise ValueError(f"it holds a name outside the folder ({visible(filename)})") from None
            writer = Writer(_inside(root, name))
            self.writers.append(writer)
            return writer

    return Factory()


def _extract_into(archive: Path, kind: str, root: Path, budget: _Budget, members: list[Member]) -> None:
    if kind == "zip":
        with zipfile.ZipFile(archive) as zipped:
            for info in zipped.infolist():
                budget.check()
                target = _inside(root, info.filename.replace("\\", "/"))
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                with zipped.open(info) as source:
                    budget.copy(source, target)
    elif kind == "tar":
        with tarfile.open(archive) as tarred:
            for info in tarred:
                budget.check()
                target = _inside(root, info.name)
                if info.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if not info.isfile():
                    raise ValueError(f"it holds a link or a special file ({visible(info.name)})")
                source = tarred.extractfile(info)
                if source is None:
                    raise ValueError(f"it holds a file that cannot be read ({visible(info.name)})")
                with source:
                    budget.copy(source, target)
    else:
        import py7zr

        for member in members:
            if member.folder:
                budget.check()
                _inside(root, member.name).mkdir(parents=True, exist_ok=True)
        factory = _seven_writer(root, budget)
        try:
            with py7zr.SevenZipFile(archive) as seven:
                seven.extract(path=root, factory=factory)
        finally:
            for writer in factory.writers:
                writer.close()


def _publish(hidden: Path, destination: Path) -> None:
    """Give the finished folder its name, over nothing but the empty folder claimed at the start.

    A rename replaces an empty folder on Linux and macOS and fails over one that holds anything;
    on Windows it fails over any folder, so the empty one is removed first, and only if still empty.
    Either way, something made there meanwhile stops it (found in review).
    """
    if os.name == "nt":
        destination.rmdir()
    os.rename(hidden, destination)


def extract(archive: Path, destination: Path, cancelled: Callable[[], bool] | None = None) -> str:
    """Extract an inspected archive into a new folder and say what happened, for the model to read."""
    archive, destination = Path(archive), Path(destination)
    kind = kind_of(archive)
    if cancelled is not None and cancelled():
        return "❌ The extraction was stopped by the user before it started."
    members, reason = inspect(archive, cancelled)    # again, as a check: nothing else can change the copy
    if reason == "it was stopped by the user":
        return "❌ The extraction was stopped by the user before it started."
    if reason:
        return f"❌ Not extracted: {reason}."
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        destination.mkdir()               # claimed: nothing else can be given this name now
    except FileExistsError:
        return f"❌ Not extracted: {destination} was made by something else after the question."
    hidden = destination.parent / f".{destination.name}.part-{uuid.uuid4().hex[:8]}"
    hidden.mkdir()
    budget = _Budget(cancelled)
    said = ""
    try:
        _extract_into(archive, kind, hidden.resolve(), budget, members)
        budget.check()                    # stopped as the last file came: not given its name
        _publish(hidden, destination)
    except _Stopped:
        said = "❌ The extraction was stopped by the user. Nothing was left behind."
    except ValueError as exc:
        said = f"❌ Not extracted: {exc}. Nothing was left behind."
    except OSError as exc:
        if destination.exists() and any(destination.iterdir()):
            said = (f"❌ Not extracted: something was put in {destination} meanwhile; it was left as it is "
                    f"and nothing was extracted.")
        else:
            said = f"❌ Not extracted: {type(exc).__name__}: {exc}. Nothing was left behind."
    except Exception as exc:  # noqa: BLE001 - a broken archive is data for the model
        said = f"❌ Not extracted: the archive is broken ({type(exc).__name__}: {exc}). Nothing was left behind."
    if said:
        shutil.rmtree(hidden, ignore_errors=True)
        try:
            destination.rmdir()           # the claimed folder, only if it is still empty
        except OSError:
            pass
        return said
    files = [member.name for member in members if not member.folder]
    shown = "\n".join(f"  {name}" for name in files[:10])
    more = f"\n  ... and {len(files) - 10} more" if len(files) > 10 else ""
    return (f"✓ Archive extracted: {budget.files} files ({_size(budget.written)}) into {destination}\n"
            f"Files:\n{shown}{more}")
