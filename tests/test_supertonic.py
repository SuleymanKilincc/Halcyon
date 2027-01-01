"""The voice: its download, the text it is given, the silence round a sentence, and who speaks."""

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from voice import models
from voice.models import VoiceModelError, ensure_supertonic, supertonic_ready
from voice.settings import TTSSettings
from voice.supertonic import SPEAKERS, spoken_text, trim
from voice.tts import Synthesizer

ROOT = Path(__file__).resolve().parent.parent
RATE = 44_100


@pytest.fixture
def published(monkeypatch):
    """A voice of two small files, as its maker published them, and what is sent instead."""
    files = {"onnx/tts.json": b"{}", "LICENSE": b"text"}
    sent, asked = dict(files), []
    monkeypatch.setattr(models, "SUPERTONIC_FILES", {name: hashlib.sha256(body).hexdigest() for name, body in files.items()})

    def download(url, dest, *, label):
        assert f"/resolve/{models.SUPERTONIC_REVISION}/" in url
        name = url.split(models.SUPERTONIC_REVISION + "/")[1]
        asked.append(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(sent[name])
    monkeypatch.setattr(models, "_download", download)
    return sent, asked


def test_only_the_missing_files_are_downloaded(published, tmp_path):
    _, asked = published
    assert not supertonic_ready(tmp_path)
    root = ensure_supertonic(tmp_path)
    assert supertonic_ready(tmp_path) and asked == ["onnx/tts.json", "LICENSE"]
    (root / "LICENSE").unlink()
    assert not supertonic_ready(tmp_path)
    ensure_supertonic(tmp_path)
    assert asked == ["onnx/tts.json", "LICENSE", "LICENSE"]


def test_a_file_damaged_later_is_downloaded_again(published, tmp_path):
    _, asked = published
    root = ensure_supertonic(tmp_path)
    (root / "LICENSE").write_bytes(b"te")
    assert not supertonic_ready(tmp_path)
    ensure_supertonic(tmp_path)
    assert supertonic_ready(tmp_path) and asked[2:] == ["LICENSE"]


def test_a_file_that_is_not_the_published_one_is_not_kept(published, tmp_path):
    published[0]["LICENSE"] = b"<html>error page</html>"
    with pytest.raises(VoiceModelError, match="LICENSE"):
        ensure_supertonic(tmp_path)
    assert not supertonic_ready(tmp_path)
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == ["tts.json"]


def test_both_speakers_are_in_the_download():
    assert {f"voice_styles/{name}.json" for name in SPEAKERS.values()} <= set(models.SUPERTONIC_FILES)


def test_setup_can_ask_about_the_voice_before_any_package_is_installed():
    """installer/machine.py runs in a bare Python: no numpy, no onnxruntime."""
    code = ("import sys; sys.modules['numpy'] = None; sys.modules['onnxruntime'] = None; "
            "from pathlib import Path; from installer.machine import cached_speech; print(cached_speech(Path('nowhere'), {'HF_HUB_CACHE': 'nowhere'}))")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.stdout.strip() == "frozenset()", done.stderr


@pytest.mark.parametrize(("written", "language", "said"), [
    ("Python 3.15 ve MCP hazır", "tr", "Paytın üç nokta on beş ve em si pi hazır."),
    ("Python 3.15 is out", "en", "Python three point one five is out."),
    ("Bu “tamam” — ya da değil !", "tr", 'Bu "tamam" - ya da değil!'),
    ("Merhaba,", "tr", "Merhaba,"),
    ("Cuma günü, cumartesi değil.", "tr", "cumaa günü, cumartesi değil."),
    ("", "tr", ""),
])
def test_the_voice_is_given_words(written, language, said):
    assert spoken_text(written, language) == said


def test_the_silence_round_a_sentence_is_cut():
    tone = 0.5 * np.sin(np.arange(RATE) * 0.05).astype(np.float32)
    wave = np.concatenate([np.zeros(RATE // 2, np.float32), tone, np.zeros(RATE, np.float32)])
    cut = trim(wave, RATE)
    assert len(cut) / RATE == pytest.approx(1 + 0.03 + 0.19, abs=0.02)
    assert abs(cut[-1]) == 0
    assert len(trim(np.zeros(RATE, np.float32), RATE)) == 0
    assert len(trim(np.zeros(3, np.float32), RATE)) == 3


def test_a_new_speaker_reads_the_next_sentence():
    heard = []

    class Voice:
        sample_rate = RATE

        def say(self, text, language, speaker, *, steps, speed):
            heard.append((text, language, speaker))
            return np.ones(10, np.int16)

    synth = Synthesizer(TTSSettings())
    synth._voices["supertonic"], synth._sample_rate = Voice(), RATE
    assert len(synth.synthesize_all("**Merhaba** dünya.", "tr")) == 10
    synth.speaker = "female"
    synth.synthesize_all("Hello there.", "en")
    synth.synthesize_all("Guten Tag.", "de")
    assert heard == [("Merhaba dünya.", "tr", "male"), ("Hello there.", "en", "female"), ("Guten Tag.", "en", "female")]


@pytest.mark.skipif(not supertonic_ready(ROOT / "models"), reason="needs the downloaded voice")
def test_the_real_voice_speaks_both_languages():
    synth = Synthesizer(TTSSettings(), ROOT / "models")
    for speaker in SPEAKERS:
        synth.speaker = speaker
        for text, language in (("Kuzey sensörü saat 10:00'da %180 yazmış.", "tr"), ("It needs 3.5 GB.", "en")):
            wave = synth.synthesize_all(text, language)
            assert wave.dtype == np.int16 and 1 < len(wave) / synth.sample_rate < 6 and np.abs(wave).max() > 3000
