"""
Supertonic 3: the voice Halcyon speaks with, on the processor through ONNX Runtime.

Chosen on 31 December 2026 over Piper, whose Turkish voice was flat and misread words
(docs/VOICE.md). One voice speaks both languages, so Halcyon stays the same person when the
language changes. Four files work in turn: how long the text takes, what it says, the sound
in a compressed form (made from noise in a few steps), and that turned into a wave. The order
follows the maker's own example (supertone-oss-archive/supertonic, py/helper.py, MIT); the weights are
under the OpenRAIL-M licence (docs/LICENSES.md) and are downloaded from the maker (voice/models.py).
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from unicodedata import normalize

import numpy as np

from voice.numbers import spell_numbers

SPEAKERS = {"male": "M1", "female": "F2"}
# Words the Turkish voice misreads, written the way they are said: foreign names it reads letter by
# letter, and "cuma", whose last vowel is long (chosen by ear from seven spellings, 31 December 2026).
TURKISH_WORDS = {"Python": "Paytın", "GitHub": "Githab", "MCP": "em si pi", "cuma": "cumaa"}
_WORDS = re.compile(rf"\b({'|'.join(TURKISH_WORDS)})\b", re.IGNORECASE)
_SPOKEN_AS = {name.lower(): said for name, said in TURKISH_WORDS.items()}
_SWAPS = str.maketrans({"–": "-", "—": "-", "−": "-", "_": " ", "“": '"', "”": '"', "‘": "'", "’": "'", "`": "'", "´": "'",
                        "[": " ", "]": " ", "|": " ", "/": " ", "#": " ", "\\": " ", "→": " ", "←": " "})


def spoken_text(text: str, language: str) -> str:
    """The text as the voice must be given it: numbers and misread names as words, plain punctuation."""
    text = spell_numbers(text, language)
    if language == "tr":
        text = _WORDS.sub(lambda m: _SPOKEN_AS[m[1].lower()], text)
    text = re.sub(r"\s+([,.!?;:])", r"\1", re.sub(r"\s+", " ", text.translate(_SWAPS))).strip()
    if text and text[-1] not in ".!?;:,…":
        text += "."
    return text


def trim(wave: np.ndarray, rate: int, before: float = 0.03, after: float = 0.19) -> np.ndarray:
    """
    Cut the silence round a sentence, and end it softly.

    The voice leaves about 1.2 s between two sentences, four times what Piper left, and it was
    heard as hesitation. What stays makes a pause of 0.22 s.
    """
    window = rate // 100
    count = len(wave) // window
    if not count:
        return wave
    level = np.sqrt(np.mean(wave[: count * window].reshape(count, window) ** 2, axis=1))
    loud = np.flatnonzero(level > max(0.004, 0.03 * float(level.max())))
    if not len(loud):
        return wave[:0]
    start = max(0, int(loud[0]) * window - int(before * rate))
    end = (int(loud[-1]) + 1) * window
    wave = wave[start:min(len(wave), end + int(0.07 * rate))].copy()
    fade = min(len(wave), rate // 25)
    wave[-fade:] *= np.linspace(1, 0, fade, dtype=wave.dtype)
    return np.concatenate([wave, np.zeros(int((after - 0.07) * rate), dtype=wave.dtype)])


class Supertonic:
    def __init__(self, root: Path, threads: int = 4) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self._duration, self._encoder, self._estimator, self._vocoder = (
            onnxruntime.InferenceSession(str(root / "onnx" / f"{name}.onnx"), options, providers=["CPUExecutionProvider"])
            for name in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder"))
        config = json.loads((root / "onnx" / "tts.json").read_text(encoding="utf-8"))
        squeeze = config["ttl"]["chunk_compress_factor"]
        self.sample_rate = int(config["ae"]["sample_rate"])
        self._frame = config["ae"]["base_chunk_size"] * squeeze
        self._channels = config["ttl"]["latent_dim"] * squeeze
        self._ids = json.loads((root / "onnx" / "unicode_indexer.json").read_text(encoding="utf-8"))
        self._styles = {}
        for speaker, name in SPEAKERS.items():
            style = json.loads((root / "voice_styles" / f"{name}.json").read_text(encoding="utf-8"))
            self._styles[speaker] = tuple(np.array(style[key]["data"], np.float32).reshape(style[key]["dims"])
                                          for key in ("style_ttl", "style_dp"))
        self._lock = threading.Lock()

    def say(self, text: str, language: str, speaker: str, *, steps: int = 8, speed: float = 1.06) -> np.ndarray:
        """One sentence as int16 samples. The same sentence always sounds the same."""
        text = normalize("NFKD", spoken_text(text, language))
        known = [self._ids[ord(c)] for c in text if ord(c) < len(self._ids) and self._ids[ord(c)] >= 0]
        if not known:
            return np.zeros(0, np.int16)
        tag = [self._ids[ord(c)] for c in f"<{language}>"], [self._ids[ord(c)] for c in f"</{language}>"]
        ids = np.array([tag[0] + known + tag[1]], np.int64)
        mask = np.ones((1, 1, ids.shape[1]), np.float32)
        style, pace = self._styles.get(speaker, self._styles["male"])
        with self._lock:
            seconds = float(self._duration.run(None, {"text_ids": ids, "style_dp": pace, "text_mask": mask})[0][0]) / speed
            meaning = self._encoder.run(None, {"text_ids": ids, "style_ttl": style, "text_mask": mask})[0]
            samples = int(seconds * self.sample_rate)
            frames = -(-samples // self._frame)
            sound = np.random.default_rng(7).standard_normal((1, self._channels, frames)).astype(np.float32)
            whole = np.ones((1, 1, frames), np.float32)
            for step in range(steps):
                sound = self._estimator.run(None, {
                    "noisy_latent": sound, "text_emb": meaning, "style_ttl": style, "latent_mask": whole, "text_mask": mask,
                    "current_step": np.array([step], np.float32), "total_step": np.array([steps], np.float32)})[0]
            wave = self._vocoder.run(None, {"latent": sound})[0][0][:samples]
        wave = trim(wave, self.sample_rate)
        return (np.clip(wave, -1, 1) * 32767).astype(np.int16)
