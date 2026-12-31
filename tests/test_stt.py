"""
Tests for speech-recognition post-processing (voice/stt.py).

Whisper is replaced by a fake model that returns scripted segments, so these
run without the model, a GPU or any download. What is tested is our logic
around Whisper: dropping wrong-language and phantom transcripts, and
loading from the local cache before ever touching the network.
"""

import sys
import types
from dataclasses import dataclass, field

import numpy as np
import pytest

from voice.settings import SAMPLE_RATE, STTSettings
from voice.stt import Transcriber, is_phantom

AUDIO = np.zeros(SAMPLE_RATE, dtype=np.float32)  # one second; long enough to be transcribed


@dataclass
class Segment:
    text: str
    avg_logprob: float = -0.5
    tokens: tuple = (1, 2)


@dataclass
class Info:
    language: str
    language_probability: float
    all_language_probs: list = field(default_factory=list)


class FakeWhisper:
    """Returns a scripted result for each requested language (None = auto-detect)."""

    def __init__(self, results):
        self.results = results
        self.requested = []

    def transcribe(self, audio, language=None, **options):
        self.requested.append(language)
        text, info = self.results[language]
        return iter([Segment(text)]), info


def transcriber_with(fake, **settings) -> Transcriber:
    t = Transcriber.__new__(Transcriber)  # skip __init__: no real model is loaded
    t.settings = STTSettings(**settings)
    t._model = fake
    return t


PORTUGUESE_GUESS = {
    # Noisy Turkish that Whisper took for Portuguese - observed in bench/stt_eval.py.
    None: ("Só um vídeo que eu gostei antes.",
           Info("pt", 0.62, [("pt", 0.62), ("tr", 0.21), ("en", 0.04)])),
}


# ------------------------------------------------------------ wrong language

def test_audio_detected_as_another_language_is_dropped_as_not_understood():
    # In the benchmark, every clip detected as a third language was
    # unintelligible; acting on it would mean acting on garbage.
    fake = FakeWhisper(PORTUGUESE_GUESS)
    result = transcriber_with(fake).transcribe(AUDIO)
    assert result.text == ""
    assert result.dropped == "unintelligible"
    assert result.is_empty                    # so the pipeline never sends it to the LLM
    assert result.language == "tr"            # the most probable candidate
    assert result.detected_language == "pt"   # the wrong detection stays visible
    assert fake.requested == [None]           # decoded once; no second pass


def test_without_dropping_the_old_behaviour_only_relabels():
    # The original behaviour: Portuguese text under a Turkish label, with
    # nothing downstream able to tell.
    fake = FakeWhisper(PORTUGUESE_GUESS)
    result = transcriber_with(fake, drop_other_languages=False).transcribe(AUDIO)
    assert result.text.startswith("Só um vídeo")
    assert result.language == "tr"


def test_a_candidate_language_is_decoded_only_once():
    fake = FakeWhisper({None: ("Hello there.", Info("en", 0.97, [("en", 0.97), ("tr", 0.01)]))})
    result = transcriber_with(fake).transcribe(AUDIO)
    assert result.language == "en"
    assert fake.requested == [None]


def test_a_forced_language_skips_detection():
    fake = FakeWhisper({"tr": ("Merhaba.", Info("tr", 1.0))})
    result = transcriber_with(fake).transcribe(AUDIO, language="tr")
    assert result.text == "Merhaba."
    assert fake.requested == ["tr"]


# ------------------------------------------------------------ phantoms

@pytest.mark.parametrize("text", ["Thank you.", "you", "  YOU ", "E aí", "Продолжение следует...",
                                  "Jangan lupa like, share, dan subscribe"])
def test_known_phantom_phrases_are_recognised(text):
    # Every one of these was produced from non-speech: in the benchmark, or
    # (the Indonesian one) in a live session, where Halcyon then answered it.
    assert is_phantom(text)


@pytest.mark.parametrize("text", [
    "Thank you, now open the folder.",  # contains a phantom, but is a real request
    "You can stop now.",
    "Teşekkür ederim, devam et.",
    "",
])
def test_real_requests_are_not_mistaken_for_phantoms(text):
    assert not is_phantom(text)


def test_a_phantom_transcript_is_dropped_and_says_why():
    fake = FakeWhisper({None: ("Thank you.", Info("en", 0.9, [("en", 0.9)]))})
    result = transcriber_with(fake).transcribe(AUDIO)
    assert result.text == ""
    assert result.dropped == "phantom"
    assert result.is_empty


def test_phantom_filter_can_be_switched_off():
    fake = FakeWhisper({None: ("Thank you.", Info("en", 0.9, [("en", 0.9)]))})
    result = transcriber_with(fake, phantom_filter=False).transcribe(AUDIO)
    assert result.text == "Thank you."


# ------------------------------------------------------------ offline-first loading

class NotCached(Exception):
    pass


def test_model_is_loaded_from_the_local_cache_without_the_network(monkeypatch):
    calls = []

    class FakeWhisperModel:
        def __init__(self, name, local_files_only=False, **options):
            calls.append(local_files_only)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel))
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.ModuleType("huggingface_hub"))
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors",
                        types.SimpleNamespace(LocalEntryNotFoundError=NotCached))

    Transcriber(STTSettings(model="base", device="cpu"))
    assert calls == [True]  # one attempt, local files only


def test_a_missing_model_is_downloaded_once_with_its_size_announced(monkeypatch, capsys):
    calls = []

    class FakeWhisperModel:
        def __init__(self, name, local_files_only=False, **options):
            calls.append(local_files_only)
            if local_files_only:
                raise NotCached(name)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel))
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.ModuleType("huggingface_hub"))
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors",
                        types.SimpleNamespace(LocalEntryNotFoundError=NotCached))

    Transcriber(STTSettings(model="base", device="cpu"))
    assert calls == [True, False]
    assert "145 MB" in capsys.readouterr().out


def test_while_listening_for_the_call_another_language_is_written_down_again_in_ours():
    fake = FakeWhisper({**PORTUGUESE_GUESS, "tr": ("Hey Halcyon, saat kaç?", Info("tr", 1.0))})
    result = transcriber_with(fake).transcribe(AUDIO, again=True)
    assert result.text == "Hey Halcyon, saat kaç?" and result.dropped == "" and result.language == "tr"
    assert fake.requested == [None, "tr"]


# ------------------------------------------------------------ without PyAV

def test_without_pyav_a_stand_in_lets_faster_whisper_load_and_refuses_files(monkeypatch):
    import importlib.util

    from voice.stt import without_pyav

    real = sys.modules.pop("av", None)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    try:
        without_pyav()
        import av
        with pytest.raises(ImportError, match="without PyAV"):
            av.open("speech.wav")
    finally:
        # Never left behind: a later test that imports PyAV would get the stand-in.
        sys.modules.pop("av", None)
        if real is not None:
            sys.modules["av"] = real


def test_every_import_of_faster_whisper_comes_after_the_stand_in():
    """
    Found by the clean-Windows install run: setup's speech step imported faster-whisper directly
    and stopped on "No module named 'av'". Here PyAV is installed, so only reading the code finds it.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    late = []
    for path in root.rglob("*.py"):
        if any(part in {"tests", "venv", ".venv", "build", "site-packages", "workspace"} for part in path.parts):
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for number, line in enumerate(lines):
            if line.strip().startswith(("from faster_whisper", "import faster_whisper")):
                if not any("without_pyav()" in earlier for earlier in lines[:number]):
                    late.append(f"{path.relative_to(root)}:{number + 1}")
    assert not late, late


def test_an_installed_pyav_is_left_alone(monkeypatch):
    from voice.stt import without_pyav

    real = types.ModuleType("av")
    monkeypatch.setitem(sys.modules, "av", real)
    without_pyav()
    assert sys.modules["av"] is real


def test_setup_installs_faster_whisper_without_pyav_but_with_what_it_uses():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    names = lambda file: {line.split("#")[0].strip().split(">")[0].split("<")[0].split("=")[0].strip().lower()
                          for line in (root / file).read_text(encoding="utf-8").splitlines() if line.split("#")[0].strip()}
    usual, alone = names("requirements.txt"), names("requirements-no-deps.txt")
    assert alone == {"faster-whisper"} and "faster-whisper" not in usual and "av" not in usual
    assert {"ctranslate2", "huggingface-hub", "tokenizers", "onnxruntime", "tqdm"} <= usual


def test_the_confidence_is_the_mean_over_the_words_of_all_segments():
    class Whisper:
        def transcribe(self, audio, **options):
            return iter([Segment("Hey Halcyon,", -0.2, (1, 2, 3)), Segment("saat kaç?", -1.0, (4,))]), Info("tr", 1.0)

    assert transcriber_with(Whisper()).transcribe(AUDIO, language="tr").confidence == pytest.approx(-0.4)
    fake = FakeWhisper({"tr": ("", Info("tr", 1.0))})
    fake.transcribe = lambda audio, **options: (iter([]), Info("tr", 1.0))
    assert transcriber_with(fake).transcribe(AUDIO, language="tr").confidence == 0.0
