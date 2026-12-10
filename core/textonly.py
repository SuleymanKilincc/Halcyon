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
    if not model.endswith(SUFFIX):
        return model
    name, _, tag = model[: -len(SUFFIX)].partition(":")
    return name if tag == "latest" else f"{name}:{tag}"


def wire_name(model: str, installed: set[str] | frozenset[str] | None) -> str:
    """The name to send to Ollama: the text-only copy when it is installed, else the model itself."""
    copy = text_name(model)
    return copy if installed and copy in installed else model


def gguf_architecture(path: str | Path) -> str | None:
    """`general.architecture` from a GGUF file's header ("clip" for a vision projector), or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(1 << 16)
    except OSError:
        return None
    if head[:4] != b"GGUF":
        return None
    key = b"general.architecture"
    at = head.find(key)
    if at < 0:
        return None
    at += len(key)
    try:
        kind, length = struct.unpack_from("<IQ", head, at)
    except struct.error:
        return None
    if kind != _GGUF_STRING or length > 256:
        return None
    return head[at + 12: at + 12 + length].decode("utf-8", "replace")


def text_only_modelfile(modelfile: str, architecture=gguf_architecture) -> str | None:
    """
    The Modelfile of `ollama show <model> --modelfile` without the FROM lines that load a vision
    projector, or None when the model has none (nothing to make).
    """
    kept, dropped = [], 0
    for line in modelfile.splitlines():
        if line.startswith("FROM ") and architecture(line[5:].strip()) == "clip":
            dropped += 1
            continue
        kept.append(line)
    if not dropped or not any(line.startswith("FROM ") for line in kept):
        return None
    return "\n".join(kept) + "\n"
