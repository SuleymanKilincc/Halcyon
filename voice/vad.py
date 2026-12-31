"""
Voice activity detection and endpointing.

Silero VAD gives a per-frame speech probability; this module turns that into
turn boundaries — when the user started talking and, more importantly, when
they stopped. The stop decision is on the critical latency path: every
millisecond of trailing silence we wait for is a millisecond of dead air the
user experiences on every single turn.
"""

from __future__ import annotations

import collections
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

import numpy as np

from voice.settings import SAMPLE_RATE, VAD_FRAME_MS, VAD_FRAME_SAMPLES, VADSettings


class VADEvent(Enum):
    NONE = auto()
    SPEECH_START = auto()
    SPEECH_END = auto()


@dataclass
class Utterance:
    audio: np.ndarray          # float32 in [-1, 1], ready for Whisper
    duration_ms: int


def _to_float32(frame: np.ndarray) -> np.ndarray:
    if frame.dtype == np.float32:
        return frame
    return frame.astype(np.float32) / 32768.0


class SileroModel:
    """
    Silero's ONNX file, run by onnxruntime. Call it with one float32 frame for its speech probability.

    Not silero_vad.load_silero_vad(): that opens a TorchScript file, and PyTorch 2.16 (17 December 2026)
    removed torch.jit.load. The answers are the same (docs/VOICE.md), and torch is not needed at all.
    """

    CONTEXT = 64  # samples of the frame before, which the network reads again in front of each frame

    def __init__(self, data: bytes) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(data, sess_options=options, providers=["CPUExecutionProvider"])
        self._rate = np.array(SAMPLE_RATE, dtype=np.int64)
        self.reset_states()

    def reset_states(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self.CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        sound = np.concatenate([self._context, frame[None]], axis=1)
        out, self._state = self._session.run(None, {"input": sound, "state": self._state, "sr": self._rate})
        self._context = sound[:, -self.CONTEXT:]
        return float(out[0, 0])


def load_detector() -> SileroModel:
    """The model from the silero-vad package, which is looked up and not imported: importing it brings torch."""
    import importlib.util

    found = importlib.util.find_spec("silero_vad")
    if found is None:
        raise ModuleNotFoundError("No module named 'silero_vad'", name="silero_vad")
    return SileroModel((Path(found.submodule_search_locations[0]) / "data" / "silero_vad.onnx").read_bytes())


class SpeechDetector:
    """
    Frame-by-frame endpointer.

    Feed it 512-sample frames; it returns an event per frame and, on
    SPEECH_END, the complete utterance including pre-roll.
    """

    def __init__(self, settings: VADSettings | None = None, threshold: float | None = None) -> None:
        self.settings = settings or VADSettings()
        self.threshold = self.settings.threshold if threshold is None else threshold
        self._model = load_detector()

        self._speech_frames = _ms_to_frames(self.settings.min_speech_ms)
        self._silence_frames = _ms_to_frames(self.settings.min_silence_ms)
        self._max_frames = _ms_to_frames(self.settings.max_utterance_ms)

        # Pre-roll ring buffer: audio from just before the VAD fired, so the
        # first consonant of the utterance is not clipped.
        self._preroll: collections.deque[np.ndarray] = collections.deque(
            maxlen=max(1, _ms_to_frames(self.settings.pre_roll_ms))
        )

        self.reset()

    def reset(self) -> None:
        self._in_speech = False
        self._speech_run = 0
        self._silence_run = 0
        self._buffer: list[np.ndarray] = []
        self._preroll.clear()
        # Silero is stateful across frames; a stale state from the previous
        # turn makes the first frames of the next one unreliable.
        if hasattr(self._model, "reset_states"):
            self._model.reset_states()

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def probability(self, frame: np.ndarray) -> float:
        # A bad frame is a caller's mistake: the network would take it and answer nonsense.
        if len(frame) != VAD_FRAME_SAMPLES:
            raise ValueError(
                f"Silero VAD requires exactly {VAD_FRAME_SAMPLES} samples at "
                f"{SAMPLE_RATE} Hz, got {len(frame)}"
            )
        return self._model(_to_float32(frame))

    def push(self, frame: np.ndarray) -> tuple[VADEvent, Utterance | None]:
        """Process one frame and report whether a turn boundary was crossed."""
        audio = _to_float32(frame)
        is_speech = self.probability(frame) >= self.threshold

        if not self._in_speech:
            self._preroll.append(audio)
            if is_speech:
                self._speech_run += 1
                if self._speech_run >= self._speech_frames:
                    self._in_speech = True
                    self._silence_run = 0
                    self._buffer = list(self._preroll)
                    self._preroll.clear()
                    return VADEvent.SPEECH_START, None
            else:
                self._speech_run = 0
            return VADEvent.NONE, None

        self._buffer.append(audio)
        if is_speech:
            self._silence_run = 0
        else:
            self._silence_run += 1
            if self._silence_run >= self._silence_frames:
                return VADEvent.SPEECH_END, self._finish()

        if len(self._buffer) >= self._max_frames:
            return VADEvent.SPEECH_END, self._finish()

        return VADEvent.NONE, None

    def _finish(self) -> Utterance:
        audio = np.concatenate(self._buffer) if self._buffer else np.zeros(0, dtype=np.float32)
        # Trim the trailing silence we deliberately waited through: Whisper
        # sometimes hallucinates filler text over long silent tails.
        tail = self._silence_run * VAD_FRAME_SAMPLES
        if tail and len(audio) > tail:
            audio = audio[:-tail]
        duration_ms = int(len(audio) * 1000 / SAMPLE_RATE)
        self.reset()
        return Utterance(audio=audio, duration_ms=duration_ms)


class BargeInDetector:
    """
    A deliberately trigger-shy detector used only while Halcyon is speaking.

    It is a separate object from the main detector, with its own threshold and
    its own Silero state, because the two answer different questions: the main
    one asks "is this speech?", this one asks "is this speech loud and
    sustained enough that it is almost certainly not our own voice coming back
    through the speakers?".
    """

    def __init__(self, settings=None) -> None:  # noqa: ANN001
        from voice.settings import BargeInSettings

        self.settings = settings or BargeInSettings()
        self._model = load_detector()
        self._needed = _ms_to_frames(self.settings.min_speech_ms)
        self._run = 0

    def reset(self) -> None:
        self._run = 0
        if hasattr(self._model, "reset_states"):
            self._model.reset_states()

    def push(self, frame: np.ndarray) -> bool:
        """Return True once sustained speech has been observed."""
        if self._model(_to_float32(frame)) >= self.settings.threshold:
            self._run += 1
        else:
            self._run = 0
        return self._run >= self._needed


def _ms_to_frames(ms: int) -> int:
    return max(1, round(ms / VAD_FRAME_MS))
