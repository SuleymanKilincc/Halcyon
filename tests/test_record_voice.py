"""
Tests for recording one's own voice (bench/record_voice.py) and reading it back in bench/wake_eval.py.
The microphone, the speech detector and Whisper are fakes.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from bench import record_voice as rv
from bench.wake_eval import calls_in
from voice.settings import SAMPLE_RATE, VAD_FRAME_SAMPLES
from voice.stt import Transcript
from voice.vad import VADEvent

PER_SECOND = SAMPLE_RATE / VAD_FRAME_SAMPLES


def frames(*levels):
    return [np.full(VAD_FRAME_SAMPLES, level, dtype=np.int16) for level in levels]


class Detector:
    """Speech is any loud frame; it ends at the first quiet one after it."""

    def reset(self):
        self.heard = []

    def push(self, frame):
        if np.abs(frame).max() > 1000:
            self.heard.append(frame)
        elif self.heard:
            audio, self.heard = np.concatenate(self.heard).astype(np.float32) / 32768, []
            return VADEvent.SPEECH_END, SimpleNamespace(audio=audio)
        return VADEvent.NONE, None


class Mic:
    def __init__(self, *takes):
        self.takes = list(takes)

    def drain(self):
        pass

    def frames(self):
        yield from self.takes.pop(0)


GOOD = frames(0, 9000, 9000, 0) + frames(*[0] * 400)
SILENT = frames(*[0] * 400)
PART = rv.Part("near", "Yakından", "Hazırlan.", ("Hey Halcyon.", "Hey Halcyon, saat kaç?"), called=True)


def record_all(folder, mic, parts=(PART,), said=None):
    return rv.run(folder, parts, mic, Detector(), ask=lambda q: None, say=(said if said is not None else []).append,
                  signal=lambda high: None, sleep=lambda s: None)


def test_a_take_ends_a_little_after_the_sentence_and_keeps_the_silence_before_it():
    audio, noticed = rv.record(GOOD, Detector())
    assert noticed and len(audio) == (4 + int(rv.AFTER * PER_SECOND)) * VAD_FRAME_SAMPLES
    assert not audio[:VAD_FRAME_SAMPLES].any()


def test_a_take_that_is_never_noticed_ends_by_itself():
    audio, noticed = rv.record(SILENT, Detector())
    assert not noticed and len(audio) <= rv.LONGEST * SAMPLE_RATE


def test_free_talk_goes_on_through_the_pauses():
    audio, noticed = rv.record(frames(*[9000, 9000, 0] * 200), Detector(), seconds=10)
    assert noticed and len(audio) == int(10 * PER_SECOND) * VAD_FRAME_SAMPLES


def test_stopping_in_the_middle_goes_on_where_it_stopped(tmp_path):
    class Stops(Mic):
        def frames(self):
            if not self.takes:
                raise KeyboardInterrupt
            yield from super().frames()

    with pytest.raises(KeyboardInterrupt):
        record_all(tmp_path, Stops(GOOD))
    assert [t.file for t in rv.load(tmp_path)] == ["near-01.wav"]
    takes = record_all(tmp_path, Mic(GOOD))                 # one take is enough now
    assert [(t.file, t.said, t.called, t.noticed) for t in takes] == [
        ("near-01.wav", "Hey Halcyon.", True, True), ("near-02.wav", "Hey Halcyon, saat kaç?", True, True)]
    record_all(tmp_path, Mic())                              # and nothing is asked for a third time
    assert rv.read_wav(tmp_path / "near-02.wav")[VAD_FRAME_SAMPLES] == 9000


def test_a_sentence_that_was_not_heard_is_asked_for_once_more_and_then_kept(tmp_path):
    said = []
    takes = record_all(tmp_path, Mic(SILENT, GOOD, SILENT, SILENT), said=said)
    assert [t.noticed for t in takes] == [True, False]
    assert sum("Bir daha" in line for line in said) == 2


def test_from_far_away_not_being_heard_is_a_result():
    far = rv.Part("far", "", "", ("x",), called=True)
    silence = np.zeros(100, dtype=np.int16)
    assert rv.problem(silence, False, far) == "" and rv.problem(silence, False, PART)
    loud = np.full(100, -32768, dtype=np.int16)
    assert rv.problem(loud, True, far)                                          # cut off by the microphone
    assert rv.problem(loud, True, rv.PARTS[-1]) == ""                           # not a whole minute again


def test_a_part_can_be_recorded_anew(tmp_path):
    record_all(tmp_path, Mic(GOOD, GOOD))
    rv.save_without(tmp_path, ["near"])
    louder = frames(0, 12000, 0) + SILENT
    record_all(tmp_path, Mic(louder, louder))
    assert len(rv.load(tmp_path)) == 2 and rv.read_wav(tmp_path / "near-01.wav").max() == 12000


def test_the_files_have_different_names_and_the_calls_are_calls():
    from voice.wake import after_call

    assert len({p.key for p in rv.PARTS}) == len(rv.PARTS)
    for part in rv.PARTS:
        assert all((after_call(s) is not None) is part.called for s in part.sentences)


def test_a_recording_goes_through_what_the_voice_loop_does():
    class Whisper:
        def __init__(self, *texts):
            self.texts, self.lengths = list(texts), []

        def transcribe(self, audio, language, hint):
            self.lengths.append(len(audio) / SAMPLE_RATE)
            return Transcript(self.texts.pop(0), language, 1.0, 0, 0)

    signal = np.concatenate(frames(*[9000] * 200, 0, 9000, 0))
    whisper = Whisper("Otobüs geldi.", "Hey Halsiyon, saat kaç?", "Hey Halsiyon, so catch")
    request, written, _ = calls_in(signal, Detector(), whisper)
    assert request == "saat kaç?" and written == ["Otobüs geldi.", "Hey Halsiyon, saat kaç?"]
    assert whisper.lengths[0] == 3.0                              # only the beginning of a long one
    assert calls_in(np.concatenate(SILENT), Detector(), Whisper())[:2] == (None, [])
    # Music that never pauses: what was said is still looked at.
    assert calls_in(np.concatenate(frames(*[9000] * 50)), Detector(), Whisper("Hey Halcyon", "Hey Halcyon"))[0] == ""


def test_a_request_that_comes_after_the_first_seconds_is_written_down_too():
    asked = []

    class Whisper:
        def transcribe(self, audio, language=None, hint=None, again=False):
            asked.append(language)
            text = "Hey Halcyon" if len(audio) <= 3 * SAMPLE_RATE else "Hey Halcyon, saat kaç?"
            return Transcript(text, language or "en", 1.0, 0, 0)

    signal = np.concatenate(frames(*[9000] * 200))
    assert calls_in(signal, Detector(), Whisper())[0] == "saat kaç?" and asked == ["tr", "en"] * 2
    asked.clear()
    assert calls_in(signal, Detector(), Whisper(), "en")[0] == "saat kaç?" and asked == [None] * 2


@pytest.mark.parametrize(("works", "code"), [(True, 0), (False, 1)])
def test_trying_the_microphone_says_whether_it_works(monkeypatch, works, code):
    import contextlib
    import sys

    monkeypatch.setitem(sys.modules, "voice.audio", SimpleNamespace(MicStream=lambda device: contextlib.nullcontext()))
    monkeypatch.setattr("voice.vad.SpeechDetector", lambda: None)
    monkeypatch.setattr(rv, "check", lambda mic: works)
    monkeypatch.setattr(sys, "argv", ["record_voice", "--check"])
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(reconfigure=lambda **k: None, write=lambda t: None, flush=lambda: None))
    assert rv.main() == code
