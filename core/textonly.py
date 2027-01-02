"""
Text-only copies of Ollama models that ship with a vision projector.

Halcyon only reads and writes text. On 10 December 2026 `qwen3.5:9b` came from the Ollama registry
with a vision projector (mmproj, 0.92 GB), and Ollama 0.40.18 loaded it with every request and kept
1152 MiB aside for it. On the 8 GB card that pushed one of the 33 layers onto the processor: 88%
on the GPU at 8k context and 36 tok/s, where the documented run had been 100% and ~41. A copy made
from the same weights without the projector (`ollama create`, no download: the blobs are shared)
loaded 33/33 layers on the GPU, used 0.84 GiB less and wrote 41 tok/s; tool calls still worked.

The planner keeps the model's own name (`qwen3.5:9b`) for its measured tables and its decisions.
Only the name sent to Ollama changes, and only when the copy exists: `wire_name`.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

SUFFIX = "-text"
_GGUF_STRING = 8


def text_name(model: str) -> str:
    """qwen3.5:9b -> qwen3.5:9b-text (a tag of the same model, so it lists next to it)."""
    name, _, tag = model.partition(":")
    return f"{name}:{tag or 'latest'}{SUFFIX}"


def base_name(model: str) -> str:
    """The model a text-only copy was made from; any other name unchanged."""
    name, _, tag = model.partition(":")
    if not tag.endswith(SUFFIX):           # "my-text" is a model's own name, not a copy (found in review)
        return model
    tag = tag[: -len(SUFFIX)]
    return name if tag == "latest" else f"{name}:{tag}"


def wire_name(model: str, installed: set[str] | frozenset[str] | None) -> str:
    """The name to send to Ollama: the text-only copy when it is installed, else the model itself."""
    copy = text_name(model)
    return copy if installed and copy in installed else model


class NotInspectable(ValueError):
    """The model's Modelfile names a file that is not a readable GGUF blob in Ollama's store."""


# The value types of GGUF metadata and the size of each fixed-size one (the GGUF spec).
_FIXED = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_ARRAY = 9
_BLOB = re.compile(r"sha256-[0-9a-f]{64}")


def _read(f, size: int) -> bytes:
    data = f.read(size)
    if len(data) != size:
        raise ValueError("the file ends inside its header")
    return data


def _skip(f, kind: int) -> None:
    if kind in _FIXED:
        f.seek(_FIXED[kind], 1)
    elif kind == _GGUF_STRING:
        (length,) = struct.unpack("<Q", _read(f, 8))
        f.seek(length, 1)
    elif kind == _ARRAY:
        inner, count = struct.unpack("<IQ", _read(f, 12))
        if inner in _FIXED:
            f.seek(_FIXED[inner] * count, 1)
        else:
            for _ in range(count):
                _skip(f, inner)
    else:
        raise ValueError(f"unknown GGUF value type {kind}")


def gguf_architecture(path: str | Path) -> str | None:
    """
    `general.architecture` from a GGUF file's metadata ("clip" for a vision projector), or None
    when the file is not GGUF or has no such key. The metadata is walked key by key, so a value
    that happens to contain the key's text is not taken for it (review).
    """
    try:
        with open(path, "rb") as f:
            if _read(f, 4) != b"GGUF":
                return None
            version, _tensors, count = struct.unpack("<IQQ", _read(f, 20))
            if version < 2:                      # version 1 used 32-bit lengths; Ollama writes 3
                return None
            for _ in range(count):
                (length,) = struct.unpack("<Q", _read(f, 8))
                if length > 1 << 16:
                    return None
                key = _read(f, length)
                (kind,) = struct.unpack("<I", _read(f, 4))
                if key == b"general.architecture" and kind == _GGUF_STRING:
                    (size,) = struct.unpack("<Q", _read(f, 8))
                    return _read(f, min(size, 256)).decode("utf-8", "replace")
                _skip(f, kind)
    except (OSError, ValueError, struct.error):
        return None
    return None


def from_lines(modelfile: str | None) -> list[str]:
    """The FROM lines of a Modelfile, which name the files a model is made of."""
    return [line for line in (modelfile or "").splitlines() if line.startswith("FROM ")]


def _blob(line: str) -> Path:
    """
    The file a FROM line of `ollama show --modelfile` names, which must be one of Ollama's own
    blobs (sha256-<64 hex digits>, a regular file): setup opens it and hands the rest back to
    `ollama create`, so a path outside Ollama's store is refused (review).
    """
    path = Path(line[5:].strip())
    if not _BLOB.fullmatch(path.name) or not path.is_file():
        raise NotInspectable(f"not one of Ollama's model files: {path}")
    return path


def text_only_modelfile(modelfile: str, architecture=gguf_architecture) -> str | None:
    """
    The Modelfile of `ollama show <model> --modelfile` without the FROM lines that load a vision
    projector, or None when the model has none (nothing to make). NotInspectable when a FROM line
    is not a readable model file: "could not look" is not "no projector" (review).
    """
    kept, dropped = [], 0
    for line in modelfile.splitlines():
        if line.startswith("FROM "):
            found = architecture(_blob(line))
            if found is None:
                raise NotInspectable(f"no GGUF architecture in {line[5:].strip()}")
            if found == "clip":
                dropped += 1
                continue
        kept.append(line)
    if not dropped or not from_lines("\n".join(kept)):
        return None
    return "\n".join(kept) + "\n"
