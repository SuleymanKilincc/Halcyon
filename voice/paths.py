"""
Paths for native libraries that open files with the system's own code page.

Measured 15 December 2026 on Windows 11, from a folder named "Süleyman Kılınç": Whisper, the
Piper voices and ONNX Runtime open their files, but espeak-ng (inside Piper) does not find its
data and **ends the whole program**, with no exception to catch; and torch.jit.load could not
open Silero's model (voice/vad.py no longer uses it). Halcyon is installed under the user's own folder, so a Turkish user name was
enough to lose the microphone. Nothing here changes anything for a path in plain ASCII.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def short_path(path: Path) -> str:
    """Windows' 8.3 name of an existing path ("C:/Users/SLEYMA~1/..."); "" when there is none."""
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer))
    return buffer.value if 0 < length < len(buffer) else ""


def ascii_folder(folder: Path, *, platform: str = sys.platform, short=short_path,  # noqa: ANN001
                 shared: Path | None = None) -> Path:
    """
    The same folder under a name in plain ASCII, for a library that cannot open any other.

    The 8.3 name when the disk keeps them. Otherwise (they can be turned off, and usually are on
    a second disk) a copy in ProgramData, whose own path is always ASCII. Raises OSError when
    neither works: an error the window can show, where the library would have closed the program.
    """
    folder = Path(folder)
    if platform != "win32" or str(folder).isascii():
        return folder
    name = short(folder)
    if name and name.isascii():
        return Path(name)
    shared = shared or Path(os.environ.get("PROGRAMDATA") or "C:/ProgramData") / "Halcyon"
    copy = shared / folder.name
    if not str(copy).isascii():
        raise OSError(f"{folder} cannot be opened by the speech engine, and {copy} cannot replace it")
    if not _same_files(folder, copy):
        shutil.copytree(folder, copy, dirs_exist_ok=True)
    return copy


def _same_files(folder: Path, copy: Path) -> bool:
    """Every file of `folder` is in `copy` with the same size: a copy cut short is made again."""
    for source in folder.rglob("*"):
        if source.is_file():
            target = copy / source.relative_to(folder)
            if not target.is_file() or target.stat().st_size != source.stat().st_size:
                return False
    return copy.is_dir()
