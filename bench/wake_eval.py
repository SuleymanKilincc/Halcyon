"""
Is "Hey Halcyon" heard when it is said, and only then?

    python -m bench.wake_eval --model small --model large-v3-turbo

    python -m bench.wake_eval --model small --recordings     # your own voice (bench/record_voice.py)

Synthesised sentences (no microphone), clean, far from the microphone and in noise, go through what
the voice loop does while it sleeps: the first seconds of each are transcribed and voice/wake.py
looks for the call. Some begin with the call, some are ordinary speech, some call another name.

It needs no graphics card, so .github/workflows/wake.yml runs it too. There is one synthetic voice
per language, so this compares settings and finds misspellings; it does not say how often a real
voice in a real room is heard.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from bench.record_voice import FOLDER
from bench.stt_eval import CONDITIONS, rng_for, speech_clip
from voice.settings import SAMPLE_RATE, STTSettings, TTSSettings
from voice.stt import Transcriber
from voice.tts import Synthesizer
from voice.wake import after_call, listen

# The sentences the hint was chosen on (16 December 2026) were replaced by these before measuring it.
CALLS = [
    ("tr", "Hey Halcyon."),
    ("tr", "Hey Halcyon, yarın alarm kurmam lazım mı?"),
    ("tr", "Hey Halcyon, notlarımı özetler misin?"),
    ("tr", "Hey Halcyon, bu klasörde kaç tane resim var?"),
    ("tr", "Hey Halcyon, İstanbul'un nüfusu ne kadar?"),
    ("tr", "Selam Halcyon, projemdeki hataları göster."),
    ("en", "Hey Halcyon."),
    ("en", "Hey Halcyon, summarise my notes, please."),
    ("en", "Hey Halcyon, how many pictures are in this folder?"),
    ("en", "Hey Halcyon, what is the population of Istanbul?"),
    ("en", "Hey Halcyon, remember that I use Python."),
    ("en", "Hi Halcyon, show me the errors in my project."),
]
# The Turkish voice reads the c of the name as in "cam"; many people will say it the English way.
SAID_ALSO = {"tr": ("Halcyon", "Halsiyon")}
OTHERS = [
    ("tr", "Otobüs yine on dakika gecikti, çok üşüdüm."),
    ("tr", "Annem akşam bize gelecekmiş."),
    ("tr", "Hey, dur bir dakika, telefonum çalıyor."),
    ("tr", "Selam, kahve içer misin?"),
    ("tr", "Bilgisayarın fanı çok ses çıkarıyor."),
    ("tr", "Halcyon dün bana hava durumunu söyledi."),
    ("tr", "Okey oynayalım mı bu akşam?"),
    ("tr", "Haberlere göre yarın kar yağacakmış."),
    ("en", "The bus was ten minutes late again."),
    ("en", "My mother is coming over tonight."),
    ("en", "Hey, wait a minute, my phone is ringing."),
    ("en", "Hi, would you like some coffee?"),
    ("en", "The fan of this computer is very loud."),
    ("en", "Halcyon told me the weather yesterday."),
    ("en", "Okay, let us play a game tonight."),
    ("en", "The news says it will snow tomorrow."),
]
# Calls to somebody else whose name is a little like it: the hardest case.
NAMES = [
    ("tr", "Hey Hakan, gelirken ekmek al."),
    ("tr", "Hey Halime, çay hazır."),
    ("tr", "Selam Hilal, ne yapıyorsun?"),
    ("tr", "Hey Can, buraya bak."),
    ("en", "Hey Harrison, buy some bread on the way."),
    ("en", "Hey Allison, the tea is ready."),
    ("en", "Hi Hannah, what are you doing?"),
    ("en", "Hey Nelson, look at this."),
]
GROUPS = (("called", CALLS), ("other speech", OTHERS), ("another name", NAMES))


def likeness(asked: str, wanted: str) -> float:
    """How like the request is to the right one, 1.0 when only capitals, spaces and points differ."""
    def plain(text: str) -> str:
        return re.sub(r"[\W_]", "", text.replace("İ", "i").replace("I", "ı").lower())
    return SequenceMatcher(None, plain(wanted), plain(asked)).ratio()


def hear(transcriber, audio, window: str):  # noqa: ANN001, ANN201
    """What the voice loop does with one utterance while it sleeps: the beginning, then all of a call."""
    from voice.pipeline import CALL_SECONDS

    head = audio[:int(CALL_SECONDS * SAMPLE_RATE)]
    heard, request = listen(transcriber, head, window)
    if request is not None and len(audio) > len(head):
        heard, again = listen(transcriber, audio, window)
        request = heard.text if again is None else again
    return heard, request


def calls_in(signal, detector, transcriber, window: str = "tr") -> tuple[str | None, list[str], float]:  # noqa: ANN001
    """
    One microphone recording, through what the voice loop does while it sleeps: the detector finds
    each utterance and its first seconds are written down. Returns what was asked after the call
    (None when no call was found), what was written, and the seconds spent writing.
    """
    from voice.settings import VAD_FRAME_SAMPLES

    # Speech the recording ends in the middle of (music that never pauses) is looked at too: the voice
    # loop would come to it later, once there is a pause or half a minute has passed.
    signal = np.concatenate([signal, np.zeros(SAMPLE_RATE, dtype=np.int16)])
    detector.reset()
    written, request, spent = [], None, 0.0
    for start in range(0, len(signal) - VAD_FRAME_SAMPLES + 1, VAD_FRAME_SAMPLES):
        _, utterance = detector.push(signal[start:start + VAD_FRAME_SAMPLES])
        if utterance is None:
            continue
        began = time.perf_counter()
        heard, asked = hear(transcriber, utterance.audio, window)
        spent += time.perf_counter() - began
        written.append(heard.text)
        request = asked if request is None else request
    return request, written, spent


def own_voice(folder, models: list[str], beam: int, window: str = "tr") -> int:  # noqa: ANN001
    from bench.record_voice import load, read_wav
    from voice.vad import SpeechDetector

    takes = load(folder)
    if not takes:
        print(f"No recordings in {folder}. Make them with: python -m bench.record_voice")
        return 1
    detector, lines = SpeechDetector(), []
    for model in models:
        os.environ["HALCYON_STT_MODEL"] = model
        transcriber = Transcriber(STTSettings(model=model, beam_size=beam))
        print(f"\n=== {transcriber.describe()} ===")
        right, total, looks, spent, length, like = {}, {}, {}, {}, {}, {}
        for take in takes:
            signal = read_wav(folder / take.file)
            request, written, seconds = calls_in(signal, detector, transcriber, window)
            called, wanted = request is not None, after_call(take.said)
            if take.called and wanted:
                like.setdefault(take.part, []).append(likeness(request or "", wanted))
                if like[take.part][-1] < 1:
                    print(f"  [{like[take.part][-1]:.2f}] {take.file:14} {wanted!r} -> {request!r}")
            for counts, add in ((right, called is take.called), (total, 1), (looks, len(written)),
                                (spent, seconds), (length, len(signal) / SAMPLE_RATE)):
                counts[take.part] = counts.get(take.part, 0) + add
            if take.called and called and not take.noticed:
                print(f"  [LATE] {take.file:14} the sound never paused, so the answer would have waited")
            if called is not take.called:
                why = "not noticed" if not written else " | ".join(written)
                print(f"  [{'MISS' if take.called else 'FALSE'}] {take.file:14} {take.said!r} -> {why!r}")
        for part in total:
            lines.append(f"{model:15} {part:6} right {right[part]}/{total[part]}  Whisper ran {looks[part]} times, "
                         f"{spent[part]:.1f} s for {length[part]:.0f} s of sound"
                         + (f"; requests exact {like[part].count(1.0)}/{len(like[part])}, "
                            f"likeness {sum(like[part]) / len(like[part]):.2f}" if part in like else ""))
    print("\n" + "\n".join(lines))
    return 0


def main() -> int:
    from voice.pipeline import CALL_SECONDS

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", help="Whisper model; may be given more than once")
    parser.add_argument("--rounds", type=int, default=1, help="how often each sentence is synthesised")
    parser.add_argument("--old-hint", action="store_true", help="expect the usual words in Turkish too")
    parser.add_argument("--window", choices=("tr", "en"), help="the window's language; otherwise that of each sentence")
    parser.add_argument("--beam", type=int, default=STTSettings.beam_size, help="Whisper's search width")
    parser.add_argument("--recordings", nargs="?", type=Path, const=FOLDER, metavar="FOLDER",
                        help="the takes of bench/record_voice.py instead of synthetic voices")
    options = parser.parse_args()
    models, beam = options.model or ["small"], options.beam
    if options.recordings:
        return own_voice(options.recordings, models, beam, options.window or "tr")
    synth = Synthesizer(TTSSettings(engine="piper"))      # the voices the published numbers were made with
    clips = []
    for group, sentences in GROUPS:
        for language, text in sentences * options.rounds:      # the voices never say it twice the same way
            spoken = {text, text.replace(*SAID_ALSO[language])} if group == "called" and language in SAID_ALSO else {text}
            for said in sorted(spoken):
                audio = speech_clip(synth, said, language)
                for condition, change in CONDITIONS.items():
                    heard = change(audio, rng_for("wake", text, condition))
                    clips.append((f"{group}, {language}", condition, said, heard))
    lines = []
    for model in models:
        os.environ["HALCYON_STT_MODEL"] = model      # used as named, also without a graphics card
        transcriber = Transcriber(STTSettings(model=model, beam_size=beam))
        print(f"\n=== {transcriber.describe()} ===")
        right, total, like, spent = {}, {}, {}, 0.0
        for group, condition, text, audio in clips:
            called = group.startswith("called")
            started = time.perf_counter()
            if options.old_hint:
                heard = transcriber.transcribe(audio[:int(CALL_SECONDS * SAMPLE_RATE)]).text
                request = after_call(heard)
            else:                                        # as voice/pipeline.py does
                heard, request = hear(transcriber, audio, options.window or group[-2:])
                heard = heard.text
            spent += time.perf_counter() - started
            ok = (request is not None) is called
            if called and after_call(text):
                like.setdefault((group, condition), []).append(likeness(request or "", after_call(text)))
            key = (group, condition)
            right[key], total[key] = right.get(key, 0) + ok, total.get(key, 0) + 1
            if not ok:
                print(f"  [{'MISS' if called else 'FALSE'}] {condition:5} {text!r} -> {heard!r}")
        for group in dict.fromkeys(clip[0] for clip in clips):
            lines.append(f"{model:15} {group:18} right: " + "  ".join(
                f"{c} {right[group, c]}/{total[group, c]}" for c in CONDITIONS))
            if any(key[0] == group for key in like):
                lines.append(f"{model:15} {group:18} likeness of the request: " + "  ".join(
                    f"{c} {sum(like[group, c]) / len(like[group, c]):.2f}" for c in CONDITIONS))
        lines.append(f"{model:15} {spent / len(clips):.2f} s for one look")
    print("\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
