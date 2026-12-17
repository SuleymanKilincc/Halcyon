"""
Was Halcyon called? "Hey Halcyon, saat kaç?" -> "saat kaç?".

There is no wake-word model. Speech is written down by Whisper anyway, so while Halcyon sleeps
(voice/pipeline.py) the beginning of each utterance is transcribed and this looks for the call in it.
That needs no training, no download and no licence, and works in both languages; the price is that
Whisper runs whenever somebody in the room speaks. docs/VOICE.md compares it with the alternatives.

Whisper has no fixed spelling for the name (Halcyon, Halsiyon, Hal Sion), so it is compared by
likeness. A greeting must come before it: the name is also one of the words Whisper is biased
towards (voice/settings.py), so on noise it can appear by itself.

Pure Python with the standard library.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

GREETINGS = frozenset({"hey", "hei", "hay", "ey", "hi", "ok", "okay", "okey", "merhaba", "selam"})
NAMES = ("halcyon", "halsiyon", "helsiyon", "halsion")
LIKENESS = 0.8
# What Whisper is told to expect while Halcyon sleeps. With the usual words (voice/settings.py) it
# wrote a Turkish call as "Hey hot job" or "Hey Hal, John" and missed most of them (docs/VOICE.md).
HINT = "Hey Halcyon"

_WORD = re.compile(r"[^\W\d_]+")


def _fold(word: str) -> str:
    return word.translate(str.maketrans({"İ": "i", "I": "i", "ı": "i"})).lower()


def _is_name(word: str) -> bool:
    return any(SequenceMatcher(None, word, name).ratio() >= LIKENESS for name in NAMES)


def _rest(text: str, last: re.Match) -> str:
    return text[last.end():].lstrip(" ,.!?;:-–—…'’\"").strip()


def after_call(text: str) -> str | None:
    """What was said after "hey Halcyon" ("" when nothing was), or None when Halcyon was not called."""
    words = list(_WORD.finditer(text or ""))
    for at, word in enumerate(words):
        greeting = _fold(word.group())
        if greeting.startswith("hey") and _is_name(greeting[3:]):          # "Heyhalcyon"
            return _rest(text, word)
        if greeting not in GREETINGS or at + 1 == len(words):
            continue
        for length in (1, 2):          # "Hal Sion" is tried only when "Hal" alone is not it
            name = words[at + 1:at + 1 + length]
            if len(name) == length and _is_name("".join(_fold(part.group()) for part in name)):
                return _rest(text, name[-1])
    return None
