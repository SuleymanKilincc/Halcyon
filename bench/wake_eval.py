"""
Is "Hey Halcyon" heard when it is said, and only then?

    python -m bench.wake_eval --model small --model large-v3-turbo

Synthesised sentences (no microphone), clean, far from the microphone and in noise, go through what
the voice loop does while it sleeps: the first seconds of each are transcribed and voice/wake.py
looks for the call. Half begin with the call, half are ordinary speech, some of it close to it.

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
from voice.wake import after_call

CALLS = [
    ("tr", "Hey Halcyon."),
    ("tr", "Hey Halcyon, saat kaç?"),
    ("tr", "Hey Halcyon, masaüstümde neler var?"),
    ("tr", "Hey Halcyon, ekran kartımın sıcaklığı kaç derece?"),
    ("tr", "Hey Halcyon, bana kısa bir hikaye anlat."),
    ("tr", "Hey Halcyon, indirilenler klasöründeki en yeni dosyayı bul."),
    ("tr", "Merhaba Halcyon, bugün hava nasıl olacak?"),
    ("en", "Hey Halcyon."),
    ("en", "Hey Halcyon, what time is it?"),
    ("en", "Hey Halcyon, what is on my desktop?"),
    ("en", "Hey Halcyon, how hot is my graphics card?"),
    ("en", "Hey Halcyon, tell me a short story."),
    ("en", "Hey Halcyon, search the web for the latest Python release."),
    ("en", "Okay Halcyon, read the first page of my thesis."),
]
OTHERS = [
    ("tr", "Akşama ne yemek yapsak acaba?"),
    ("tr", "Hey Hasan, kapıyı açar mısın?"),
    ("tr", "Hey Halil, yarın geliyor musun?"),
    ("tr", "Dün akşam maçı izledin mi, son dakikada gol oldu."),
    ("tr", "Halcyon diye bir program yapıyorum."),
    ("tr", "Tamam, ben birazdan çıkıyorum."),
    ("tr", "Merhaba, nasılsın, çoktandır görüşemedik."),
    ("en", "What should we have for dinner tonight?"),
    ("en", "Hey Alison, can you open the door?"),
    ("en", "Hey Helen, are you coming tomorrow?"),
    ("en", "Did you see the game last night?"),
    ("en", "I am writing a program called Halcyon."),
    ("en", "Okay, hold on, I will be there in a minute."),
    ("en", "Hi, how have you been?"),
]


def main() -> int:
    from voice.pipeline import CALL_SECONDS

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", help="Whisper model; may be given more than once")
    models = parser.parse_args().model or ["small"]
    synth = Synthesizer()
    clips = []
    for called, sentences in ((True, CALLS), (False, OTHERS)):
        for language, text in sentences:
            audio = speech_clip(synth, text, language)
            for condition, change in CONDITIONS.items():
                heard = change(audio, rng_for("wake", text, condition))
                clips.append((called, condition, text, heard[:int(CALL_SECONDS * SAMPLE_RATE)]))
    lines = []
    for model in models:
        os.environ["HALCYON_STT_MODEL"] = model      # used as named, also without a graphics card
        transcriber = Transcriber(STTSettings(model=model))
        print(f"\n=== {transcriber.describe()} ===")
        right, total, spent = {}, {}, 0.0
        for called, condition, text, audio in clips:
            started = time.perf_counter()
            heard = transcriber.transcribe(audio).text
            spent += time.perf_counter() - started
            ok = (after_call(heard) is not None) is called
            key = (called, condition)
            right[key], total[key] = right.get(key, 0) + ok, total.get(key, 0) + 1
            if called or not ok:
                print(f"  [{'ok  ' if ok else 'MISS' if called else 'FALSE'}] {condition:5} {text!r} -> {heard!r}")
        for called, name in ((True, "called and heard"), (False, "not called and left alone")):
            lines.append(f"{model:15} {name:26} " + "  ".join(
                f"{c} {right[called, c]}/{total[called, c]}" for c in CONDITIONS))
        lines.append(f"{model:15} {spent / len(clips):.2f} s for one look")
    print("\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
