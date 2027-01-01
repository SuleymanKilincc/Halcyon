"""
Model resolution and download for the voice pipeline.

Halcyon speaks with Supertonic 3, fetched from its maker's repository on HuggingFace. The
Piper voices are still fetched for the benchmarks that use them. faster-whisper downloads its
own models on first use via huggingface_hub.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

PIPER_REPO = "rhasspy/piper-voices"
PIPER_BASE = f"https://huggingface.co/{PIPER_REPO}/resolve/main"


class VoiceModelError(RuntimeError):
    pass


@dataclass(frozen=True)
class PiperVoiceFiles:
    voice_id: str
    onnx: Path
    config: Path


def _split_voice_id(voice_id: str) -> tuple[str, str, str]:
    """
    Split a Piper voice id into (locale, name, quality).

    Voice ids look like ``tr_TR-dfki-medium`` or ``en_US-hfc_female-medium``.
    Locale and quality never contain a hyphen, and speaker names use
    underscores rather than hyphens, so a plain split is unambiguous.
    """
    parts = voice_id.split("-")
    if len(parts) != 3:
        raise VoiceModelError(
            f"Malformed Piper voice id {voice_id!r}; "
            "expected '<locale>-<name>-<quality>', e.g. 'tr_TR-dfki-medium'"
        )
    return parts[0], parts[1], parts[2]


def piper_remote_paths(voice_id: str) -> tuple[str, str]:
    """Return the repo-relative (onnx, config) paths for a voice id."""
    locale, name, quality = _split_voice_id(voice_id)
    family = locale.split("_")[0]
    stem = f"{family}/{locale}/{name}/{quality}/{voice_id}"
    return f"{stem}.onnx", f"{stem}.onnx.json"


def _download(url: str, dest: Path, *, label: str) -> None:
    # Carriage-return progress is for a human watching a terminal. Piped into
    # a log or a tool it produces thousands of useless lines, so only emit it
    # when stdout is actually a terminal.
    show_progress = sys.stdout.isatty()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            with open(tmp, "wb") as handle:
                while True:
                    chunk = response.read(1 << 16)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if total and show_progress:
                        pct = done * 100 // total
                        print(f"\r  {label}: {pct:3d}%  ({done >> 20} / {total >> 20} MB)",
                              end="", flush=True)
            if total and show_progress:
                print()
    except Exception as exc:  # noqa: BLE001 - re-raised with context
        tmp.unlink(missing_ok=True)
        raise VoiceModelError(f"Failed to download {label} from {url}: {exc}") from exc

    # Only publish the final name once the body is complete, so an interrupted
    # download can never be mistaken for a usable model on the next run.
    tmp.replace(dest)


# ---------------------------------------------------------------- Supertonic 3
# This file uses the standard library only: setup reads it before any package is installed.

# The maker ended development in September 2026 and points to this archive. Its nine files are the same,
# byte for byte, as those of Supertone/supertonic-3 at 3cadd1e, which the sums below were taken from.
SUPERTONIC_REPO = "supertone-oss-archive/supertonic-3"
SUPERTONIC_REVISION = "aafc6e32416a594460b32413efc49d7fe4ce6d46"
# Checked after the download: a file cut short or replaced must not be loaded.
SUPERTONIC_FILES = {
    "onnx/duration_predictor.onnx": "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db",
    "onnx/text_encoder.onnx": "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff",
    "onnx/vector_estimator.onnx": "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c",
    "onnx/vocoder.onnx": "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba",
    "onnx/tts.json": "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09",
    "onnx/unicode_indexer.json": "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f",
    "voice_styles/M1.json": "e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b",
    "voice_styles/F2.json": "7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6",
    "LICENSE": "0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f",
}


def supertonic_folder(models_dir: Path) -> Path:
    return Path(models_dir) / "supertonic-3"


def _as_published(path: Path, expected: str) -> bool:
    """The file is there and whole. All nine take 0.4 s, so a damaged one is found at every start."""
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest() == expected


def supertonic_ready(models_dir: Path) -> bool:
    """Every file is there, with the contents the maker published."""
    root = supertonic_folder(models_dir)
    return all(_as_published(root / name, expected) for name, expected in SUPERTONIC_FILES.items())


def ensure_supertonic(models_dir: Path) -> Path:
    """The folder with the voice, after downloading what is missing or damaged (about 400 MB in all)."""
    root = supertonic_folder(models_dir)
    for name, expected in SUPERTONIC_FILES.items():
        target = root / name
        if _as_published(target, expected):
            continue
        fresh = target.with_name(target.name + ".new")
        _download(f"https://huggingface.co/{SUPERTONIC_REPO}/resolve/{SUPERTONIC_REVISION}/{name}", fresh, label=f"voice {target.name}")
        if not _as_published(fresh, expected):
            fresh.unlink()
            raise VoiceModelError(f"The voice file {name} did not arrive as published. Try again.")
        fresh.replace(target)
    return root


# ---------------------------------------------------------------- Piper

def ensure_piper_voice(voice_id: str, models_dir: Path) -> PiperVoiceFiles:
    """
    Make sure a Piper voice is present locally, downloading it if needed.

    Returns the paths to the .onnx weights and the .onnx.json config.
    """
    target_dir = Path(models_dir) / "piper" / voice_id
    onnx = target_dir / f"{voice_id}.onnx"
    config = target_dir / f"{voice_id}.onnx.json"

    if onnx.exists() and config.exists():
        return PiperVoiceFiles(voice_id, onnx, config)

    onnx_path, config_path = piper_remote_paths(voice_id)
    print(f"Downloading Piper voice {voice_id} ...")
    if not config.exists():
        _download(f"{PIPER_BASE}/{config_path}", config, label=f"{voice_id} config")
    if not onnx.exists():
        _download(f"{PIPER_BASE}/{onnx_path}", onnx, label=f"{voice_id} weights")

    # A config that does not parse means we downloaded an HTML error page.
    try:
        json.loads(config.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(target_dir, ignore_errors=True)
        raise VoiceModelError(
            f"Piper voice {voice_id!r} did not download correctly "
            f"(config is not valid JSON). Check that the voice id exists in {PIPER_REPO}."
        ) from exc

    return PiperVoiceFiles(voice_id, onnx, config)


if __name__ == "__main__":
    from voice.settings import DEFAULT

    print(ensure_supertonic(DEFAULT.models_dir))
