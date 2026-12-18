"""
Is "Hey Halcyon" heard when it is said, and only then?

    python -m bench.wake_eval --model small --model large-v3-turbo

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
import sys
import time

from bench.stt_eval import CONDITIONS, rng_for, speech_clip
from voice.settings import SAMPLE_RATE, STTSettings
from voice.stt import Transcriber
from voice.tts import Synthesizer
from voice.wake import HINT, after_call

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


def main() -> int:
    from voice.pipeline import CALL_SECONDS

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", help="Whisper model; may be given more than once")
    parser.add_argument("--rounds", type=int, default=1, help="how often each sentence is synthesised")
    parser.add_argument("--old-hint", action="store_true", help="expect the usual words in Turkish too")
    options = parser.parse_args()
    models = options.model or ["small"]
    synth = Synthesizer()
    clips = []
    for group, sentences in GROUPS:
        for language, text in sentences * options.rounds:      # the voices never say it twice the same way
            spoken = {text, text.replace(*SAID_ALSO[language])} if group == "called" and language in SAID_ALSO else {text}
            for said in sorted(spoken):
                audio = speech_clip(synth, said, language)
                for condition, change in CONDITIONS.items():
                    heard = change(audio, rng_for("wake", text, condition))
                    clips.append((f"{group}, {language}", condition, said, heard[:int(CALL_SECONDS * SAMPLE_RATE)]))
    lines = []
    for model in models:
        os.environ["HALCYON_STT_MODEL"] = model      # used as named, also without a graphics card
        transcriber = Transcriber(STTSettings(model=model))
        print(f"\n=== {transcriber.describe()} ===")
        right, total, spent = {}, {}, 0.0
        for group, condition, text, audio in clips:
            called = group.startswith("called")
            hint = HINT if group.endswith("tr") and not options.old_hint else None      # as voice/pipeline.py does
            started = time.perf_counter()
            heard = transcriber.transcribe(audio, hint=hint, again=not options.old_hint).text      # as voice/pipeline.py does
            spent += time.perf_counter() - started
            ok = (after_call(heard) is not None) is called
            key = (group, condition)
            right[key], total[key] = right.get(key, 0) + ok, total.get(key, 0) + 1
            if not ok:
                print(f"  [{'MISS' if called else 'FALSE'}] {condition:5} {text!r} -> {heard!r}")
        for group in dict.fromkeys(clip[0] for clip in clips):
            lines.append(f"{model:15} {group:18} right: " + "  ".join(
                f"{c} {right[group, c]}/{total[group, c]}" for c in CONDITIONS))
        lines.append(f"{model:15} {spent / len(clips):.2f} s for one look")
    print("\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
