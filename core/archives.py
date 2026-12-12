"""
Extracting an archive the user allowed, safely.

`tools.extract_archive` reads the archive's list of files first, without writing anything, and the
window shows it on a card: how many files, how large, the first names, and the new folder they go
into. Then this module extracts it:

- only into a new folder in the workspace, never over anything that exists;
- refusing what an archive must not do: a name that climbs out of the folder ("../", "C:\\",
  "/etc"), links, devices, names Windows cannot hold, and more than `LIMIT_FILES` files or
  `LIMIT_BYTES` bytes. The size is counted as the bytes are written, not taken from the archive's
  own header, so an archive that lies about its size (a "zip bomb") stops at the limit;
- into a hidden folder first, renamed to the real one only when everything is out, so a stopped or
  failed extraction leaves nothing half done;
- stoppable with the window's stop button.

ZIP, TAR (also .tar.gz, .tgz, .tar.bz2, .tar.xz) and 7z. Encrypted archives are refused: there is
no way to ask for the password yet.
"""

from __future__ import annotations

import shutil
import tarfile
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

LIMIT_FILES = 10_000
LIMIT_BYTES = 1024 ** 3                 # 1 GB unpacked
SHOWN_NAMES = 15                        # names on the card
_CHUNK = 1024 * 1024

_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


@dataclass(frozen=True)
class Member:
    name: str          # relative, with "/" between parts
    size: int          # as the archive says; checked again while writing
    folder: bool = False


def kind_of(archive: Path) -> str:
    """"zip", "tar", "7z" or "" (by the name, then by the content)."""
    name = archive.name.lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
        return "tar"
    if name.endswith(".7z"):
        return "7z"
    return ""


def _bad_name(name: str) -> str:
    """Why a member's name cannot be written inside the folder, or ""."""
    if not name or not name.strip("/"):
        return "a file without a name"
    for char in name:
        if unicodedata.category(char) in ("Cc", "Cf", "Co", "Cs"):
            return f"a name with a hidden character (U+{ord(char):04X})"
    if name.startswith("/") or (len(name) > 1 and name[1] == ":") or ":" in name:
        return f"a name outside the folder ({name})"
    for part in PurePosixPath(name).parts:
        if part == "..":
            return f"a name that climbs out of the folder ({name})"
        if part.split(".")[0].upper() in _DEVICES or part != part.rstrip(" ."):
            return f"a name Windows cannot hold ({name})"
        if any(char in part for char in '<>"|?*'):
            return f"a name Windows cannot hold ({name})"
    return ""


def _members(archive: Path, kind: str) -> list[Member]:
    """The archive's list of files. Raises ValueError for what cannot be extracted safely."""
    members: list[Member] = []
    if kind == "zip":
        with zipfile.ZipFile(archive) as zipped:
            for info in zipped.infolist():
                if info.flag_bits & 0x1:
                    raise ValueError("it is encrypted")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ValueError(f"it holds a link ({info.filename})")
                members.append(Member(info.filename.replace("\\", "/"), info.file_size, info.is_dir()))
    elif kind == "tar":
        with tarfile.open(archive) as tarred:
            for info in tarred.getmembers():
                if info.issym() or info.islnk():
                    raise ValueError(f"it holds a link ({info.name})")
                if not (info.isfile() or info.isdir()):
                    raise ValueError(f"it holds a device or another special file ({info.name})")
                members.append(Member(info.name, info.size, info.isdir()))
    elif kind == "7z":
        import py7zr

        with py7zr.SevenZipFile(archive) as seven:
            if seven.needs_password():
                raise ValueError("it is encrypted")
            for info in seven.list():
                if info.is_symlink:
                    raise ValueError(f"it holds a link ({info.filename})")
                members.append(Member(info.filename.replace("\\", "/"), int(info.uncompressed or 0),
                                      bool(info.is_directory)))
    else:
        raise ValueError("it is not a ZIP, TAR or 7z archive")
    return members


def inspect(archive: Path) -> tuple[list[Member], str]:
    """The archive's files, and why it cannot be extracted ("" when it can). Writes nothing."""
    kind = kind_of(archive)
    try:
        members = _members(archive, kind)
    except ValueError as exc:
        return [], str(exc)
    except (OSError, zipfile.BadZipFile, tarfile.TarError, EOFError) as exc:
        return [], f"it cannot be read as an archive ({type(exc).__name__})"
    except Exception as exc:  # noqa: BLE001 - py7zr raises its own kinds
        return [], f"it cannot be read as an archive ({type(exc).__name__})"
    if len(members) > LIMIT_FILES:
        return members, f"it holds {len(members)} files, more than {LIMIT_FILES}"
    total = sum(member.size for member in members)
    if total > LIMIT_BYTES:
        return members, f"it unpacks to {_size(total)}, more than {_size(LIMIT_BYTES)}"
    seen: set[str] = set()
    for member in members:
        reason = _bad_name(member.name)
        if reason:
            return members, f"it holds {reason}"
        key = member.name.strip("/").lower()
        if key in seen and not member.folder:
            return members, f"it holds the same name twice ({member.name})"
        seen.add(key)
    return members, ""


def destination_for(archive: Path, workspace: Path, extract_to: str = "") -> Path:
    """A new folder in the workspace: the name asked for or the archive's, with " (2)" if it is taken."""
    base = Path(extract_to).name if extract_to else archive.name
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".tbz2", ".txz", ".tar", ".zip", ".7z"):
        if base.lower().endswith(suffix) and len(base) > len(suffix):
            base = base[: -len(suffix)]
            break
    base = base.strip(" .") or "archive"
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
    """The question's text. "Path:" is the new folder: the broker checks it like any target."""
    files = [member for member in members if not member.folder]
    names = "\n".join(f"  {member.name}" for member in files[:SHOWN_NAMES])
    more = f"\n  ... and {len(files) - SHOWN_NAMES} more" if len(files) > SHOWN_NAMES else ""
    return (f"Archive: {archive}\nPath: {destination}\n"
            f"Files: {len(files)} ({_size(sum(member.size for member in files))} unpacked)\n"
            f"First files:\n{names}{more}")


class _Stopped(Exception):
    pass


class _Budget:
    """Counts what is really written, whatever the archive says."""

    def __init__(self, cancelled: Callable[[], bool] | None) -> None:
        self.written = 0
        self.files = 0
        self.cancelled = cancelled

    def copy(self, source, target: Path) -> None:  # noqa: ANN001 - a binary file object
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as out:
            while True:
                if self.cancelled is not None and self.cancelled():
                    raise _Stopped
                chunk = source.read(_CHUNK)
                if not chunk:
                    break
                self.written += len(chunk)
                if self.written > LIMIT_BYTES:
                    raise ValueError(f"it unpacked to more than {_size(LIMIT_BYTES)}, more than it said")
                out.write(chunk)
        self.files += 1
        if self.files > LIMIT_FILES:
            raise ValueError(f"it holds more than {LIMIT_FILES} files")


def _inside(root: Path, name: str) -> Path:
    target = (root / name).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"it holds a name outside the folder ({name})")
    return target


def _extract_into(archive: Path, kind: str, root: Path, budget: _Budget) -> None:
    if kind == "zip":
        with zipfile.ZipFile(archive) as zipped:
            for info in zipped.infolist():
                target = _inside(root, info.filename.replace("\\", "/"))
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                with zipped.open(info) as source:
                    budget.copy(source, target)
    elif kind == "tar":
        with tarfile.open(archive) as tarred:
            for info in tarred:
                target = _inside(root, info.name)
                if info.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if not info.isfile():
                    raise ValueError(f"it holds a link or a special file ({info.name})")
                source = tarred.extractfile(info)
                if source is None:
                    raise ValueError(f"it holds a file that cannot be read ({info.name})")
                with source:
                    budget.copy(source, target)
    else:
        import py7zr

        # py7zr writes the files itself. The names were checked (`inspect`), links refused, and
        # the size is measured after; a 7z file cannot claim a smaller size than it unpacks to,
        # since its decoder stops at the size in its header.
        with py7zr.SevenZipFile(archive) as seven:
            seven.extractall(path=root)
        for path in root.rglob("*"):
            if path.is_symlink():
                raise ValueError(f"it holds a link ({path.name})")
            if path.is_file():
                budget.written += path.stat().st_size
                budget.files += 1
        if budget.written > LIMIT_BYTES or budget.files > LIMIT_FILES:
            raise ValueError("it unpacked to more than it said")
        if budget.cancelled is not None and budget.cancelled():
            raise _Stopped


def extract(archive: Path, destination: Path, cancelled: Callable[[], bool] | None = None) -> str:
    """Extract an inspected archive into a new folder and say what happened, for the model to read."""
    archive, destination = Path(archive), Path(destination)
    kind = kind_of(archive)
    members, reason = inspect(archive)          # again: the archive may have changed since the card
    if reason:
        return f"❌ Not extracted: {reason}."
    if destination.exists():
        return f"❌ Not extracted: {destination} was made by something else after the question."
    if cancelled is not None and cancelled():
        return "❌ The extraction was stopped by the user before it started."
    destination.parent.mkdir(parents=True, exist_ok=True)
    hidden = destination.parent / f".{destination.name}.part-{uuid.uuid4().hex[:8]}"
    hidden.mkdir()
    budget = _Budget(cancelled)
    try:
        _extract_into(archive, kind, hidden.resolve(), budget)
        hidden.rename(destination)
    except _Stopped:
        shutil.rmtree(hidden, ignore_errors=True)
        return "❌ The extraction was stopped by the user. Nothing was left behind."
    except ValueError as exc:
        shutil.rmtree(hidden, ignore_errors=True)
        return f"❌ Not extracted: {exc}. Nothing was left behind."
    except Exception as exc:  # noqa: BLE001 - a broken archive is data for the model
        shutil.rmtree(hidden, ignore_errors=True)
        return f"❌ Not extracted: the archive is broken ({type(exc).__name__}: {exc}). Nothing was left behind."
    files = [member.name for member in members if not member.folder]
    shown = "\n".join(f"  {name}" for name in files[:10])
    more = f"\n  ... and {len(files) - 10} more" if len(files) > 10 else ""
    return (f"✓ Archive extracted: {budget.files} files ({_size(budget.written)}) into {destination}\n"
            f"Files:\n{shown}{more}")
