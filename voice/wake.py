"""
Was Halcyon called? "Hey Halcyon, saat kaç?" -> "saat kaç?".

There is no wake-word model. Speech is written down by Whisper anyway, so while Halcyon sleeps
(voice/pipeline.py) the beginning of each utterance is transcribed and this looks for the call in it.
That needs no training, no download and no licence, and works in both languages; the price is that
Whisper runs whenever somebody in the room speaks. docs/VOICE.md compares it with the alternatives.

Whisper has no fixed spelling for the name (Halcyon, Halsiyon, Hal Sion), so it is compared by
likeness. A greeting must come before it: the name is also one of the words Whisper is biased
towards (voice/settings.py), so on noise it can appear by itself.

No library is needed here: `listen` is given the transcriber.
"""

from __future__ import annotations

import re
from dataclasses import replace
from difflib import SequenceMatcher

from voice.language import guess_language

GREETINGS = frozenset({"hey", "hei", "hay", "ey", "hi", "ok", "okay", "okey", "merhaba", "selam"})
NAMES = ("halcyon", "halsiyon", "helsiyon", "halsion")
LIKENESS = 0.8
# What Whisper is told to expect while Halcyon sleeps in a Turkish window. With the usual words
# (voice/settings.py) it wrote a Turkish call as "Hey hot job" or "Hey Hal, John" (docs/VOICE.md).
HINT = "Hey Halcyon"
# In a Turkish window a call is also written down as English, and that is taken when Whisper is this
# much surer of it (mean log-probability). Measured with both models: docs/VOICE.md.
ENGLISH_BY = 0.1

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


def names_it(text: str) -> bool:
    """Is the name anywhere in it, with a greeting or without?"""
    words = [_fold(word.group()) for word in _WORD.finditer(text or "")]
    return any(_is_name(word) for word in words) or any(_is_name(a + b) for a, b in zip(words, words[1:]))


def listen(transcriber, audio, window: str, forced: bool = False):  # noqa: ANN001, ANN201
    """
    Write `audio` down, expecting that it may begin with the call. Returns the transcript and what
    was asked after the call ("" when nothing was), or None in its place when Halcyon was not called.

    "Hey Halcyon" sounds English, so Whisper, left to guess, took "Hey Halcyon, saat kaç?" for
    English and wrote "so how'd it go?". In a Turkish `window` it is told the language instead. Only
    when the name is there is the audio written down as English too, for an English request, and not
    when the user `forced` the language (HALCYON_STT_LANGUAGE).
    """
    if window != "tr":
        heard = transcriber.transcribe(audio, again=True)
        return heard, after_call(heard.text)
    heard = transcriber.transcribe(audio, language="tr", hint=HINT)
    if forced or not names_it(heard.text):
        return heard, after_call(heard.text)
    request, english = after_call(heard.text), transcriber.transcribe(audio, language="en", hint=HINT)
    asked = after_call(english.text)
    if request is None and asked is None:
        return heard, None
    surer = english.confidence > heard.confidence + ENGLISH_BY
    first = _WORD.search(english.text)
    if surer and asked is None and first and _fold(first.group()) in GREETINGS:
        return english, None                     # "Hey Allison, ...": somebody else was called
    if request is None or (surer and (asked is not None or (request and english.text))):
        # The call may be missing from the better text; then all of it is the request. Not after a
        # bare call, though: over music one was written as "See you".
        heard, request = english, english.text if asked is None else asked
    # The large model writes English as English even when told it is Turkish: go by the words.
    return replace(heard, language=guess_language(request, fallback=heard.language)), request
