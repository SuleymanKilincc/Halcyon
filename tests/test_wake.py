"""
Tests for answering only after "Hey Halcyon": finding the call in a transcript (voice/wake.py), the
voice loop asleep and awake (voice/pipeline.py), and the setting (ui/session.py). The microphone,
Whisper and the voices are fakes: how Whisper really spells the name is measured, not tested here.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from test_ui_session import FakeVoiceLoop, make, wait_for
from voice import pipeline
from voice.pipeline import CALL_SECONDS, FOLLOW_UP_SECONDS, State, VoiceEvents, VoiceLoop
from voice.settings import SAMPLE_RATE
from voice.stt import Transcript
from voice.vad import VADEvent
from voice.wake import HINT, after_call, listen


@pytest.mark.parametrize(("said", "request_"), [
    ("Hey Halcyon, saat kaç?", "saat kaç?"),
    ("Hey Halcyon.", ""),
    ("hey halsiyon masaüstümde ne var", "masaüstümde ne var"),
    ("Hey, Hal Sion! What time is it?", "What time is it?"),
    ("HEY HALCYON İstanbul'da hava nasıl", "İstanbul'da hava nasıl"),
    ("Ey Helsiyon, dur.", "dur."),
    ("Tamam. Hey Halcion, not al.", "not al."),
    ("Okay Halcyon - stop", "stop"),
    ("Heyhalcyon saat kaç?", "saat kaç?"),
])
def test_the_call_is_found_however_the_name_is_spelled(said, request_):
    assert after_call(said) == request_


@pytest.mark.parametrize("said", [
    "", "Hey", "Heyhat, gitti", "Halcyon", "Python Halcyon masaüstü", "Halcyon diye bir program var", "Hey Hasan, gel buraya",
    "Hey Halil, nasılsın?", "Hey Hakan", "Hey, how are you?", "Hey Alison, come here", "Hey Harry, son!",
    "Selam Halime", "Merhaba, hal böyle olunca", "Hey Helen, listen", "Okay, hello everyone",
])
def test_other_speech_is_not_a_call(said):
    assert after_call(said) is None


class Detector:
    """Frames are the events themselves: ("start",) or ("end", seconds)."""

    def push(self, frame):
        if frame[0] == "start":
            return VADEvent.SPEECH_START, None
        return VADEvent.SPEECH_END, SimpleNamespace(audio=np.zeros(int(frame[1] * SAMPLE_RATE), dtype=np.float32))

    def reset(self):
        pass


class Clock:
    now = 1000.0

    def monotonic(self):
        return self.now

    def perf_counter(self):
        return self.now


@pytest.fixture
def loop(monkeypatch):
    for name in ("Transcriber", "Synthesizer", "SpeechDetector", "BargeInDetector"):
        monkeypatch.setattr(pipeline, name, lambda *a: SimpleNamespace(reset=lambda: None))
    clock = Clock()
    monkeypatch.setattr(pipeline, "time", clock)
    seen = []
    events = VoiceEvents(on_user=lambda t: seen.append(("user", t.text)), on_awake=lambda a: seen.append(("awake", a)),
                         on_speech_start=lambda: seen.append(("prewarm",)))
    made = VoiceLoop(lambda transcript: iter(["ok."]), events=events)
    made.detector, made.clock, made.seen, made.said, made.lengths, made.hints = Detector(), clock, seen, [], [], []
    made._speak = lambda sentence, language, timings: made.said.append(sentence) or True
    made.state = State.LISTENING

    def hear(text, seconds=1.0, head=None):
        def transcribe(audio, language=None, hint=None, again=False):
            made.hints.append(hint)
            made.lengths.append(len(audio) / SAMPLE_RATE)
            short = head is not None and len(audio) < seconds * SAMPLE_RATE
            return Transcript(head if short else text, language or "tr", 1.0, 0, 0)
        made.transcriber = SimpleNamespace(transcribe=transcribe)
        mic = SimpleNamespace(drain=lambda: None)
        made._hear(("start",), mic)
        made.clock.now += seconds
        made._hear(("end", seconds), mic)
        assert made.state is State.LISTENING
    made.hear = hear
    return made


def users(loop):
    return [event[1] for event in loop.seen if event[0] == "user"]


def test_without_the_setting_everything_is_answered(loop):
    loop.hear("saat kaç")
    assert users(loop) == ["saat kaç"] and loop.seen[0] == ("awake", True)


def test_asleep_other_speech_goes_nowhere(loop):
    loop.wake_word = True
    loop.hear("akşama ne yesek")
    assert loop.seen == [("awake", False)] and loop.said == []       # not shown, and the model is not woken


def test_a_call_is_answered_without_the_call_in_it(loop):
    loop.wake_word = True
    loop.hear("Hey Halcyon, saat kaç?")
    assert users(loop) == ["saat kaç?"] and ("prewarm",) in loop.seen and loop.said == ["ok."]
    loop.hear("peki yarın?")
    assert loop.hints == [HINT, HINT, None]           # told to expect the call only while asleep


def test_in_an_english_window_the_usual_words_are_expected(loop):
    loop.wake_word, loop.called_in = True, "en"
    loop.hear("Hey Halcyon, what time is it?")
    assert loop.hints == [None] and users(loop) == ["what time is it?"]


def test_after_a_reply_the_next_sentence_needs_no_call_for_a_while(loop):
    loop.wake_word = True
    loop.hear("Hey Halcyon, saat kaç?")
    loop.clock.now += FOLLOW_UP_SECONDS - 1
    loop.hear("peki yarın?", seconds=3)               # begins in time, ends after it
    assert users(loop)[-1] == "peki yarın?"
    loop.clock.now += FOLLOW_UP_SECONDS + 1
    loop.hear("sana demedim")
    assert users(loop)[-1] == "peki yarın?" and loop.seen[-1] == ("awake", False)


def test_a_bare_call_is_answered_and_waits_for_the_request(loop):
    loop.wake_word, loop.called_in = True, "en"
    loop.hear("Hey Halcyon")
    assert loop.said == ["Yes?"] and users(loop) == []
    loop.hear("what time is it")
    assert users(loop) == ["what time is it"]


def test_only_the_beginning_of_long_speech_is_transcribed_unless_it_is_a_call(loop):
    loop.wake_word = True
    loop.hear("uzun bir televizyon konuşması", seconds=20, head="uzun bir")
    assert loop.lengths == [CALL_SECONDS]             # and written down once: the name is not in it
    loop.lengths.clear()
    loop.hear("Hey Halcyon, bana uzun bir hikaye anlat", seconds=6, head="Hey Halcyon, bana")
    assert loop.lengths == [CALL_SECONDS] * 2 + [6.0] * 2 and users(loop) == ["bana uzun bir hikaye anlat"]


def whisper(turkish, english, surer=0.0):
    """Writes the audio down as told; `surer`: how much more certain the English is."""
    def transcribe(audio, language=None, hint=None, again=False):
        asked.append(language)
        return Transcript(english if language == "en" else turkish, language or "en", 1.0, 0, 0,
                          confidence=surer if language == "en" else 0.0)
    asked = []
    return SimpleNamespace(transcribe=transcribe, asked=asked)


@pytest.mark.parametrize(("turkish", "english", "surer", "request_", "language"), [
    # What Whisper small wrote for a real voice (docs/VOICE.md).
    ("Hey Halcyon, bugün hava nasıl?", "Hey Halcyon, would you like to have a look?", -0.3, "bugün hava nasıl?", "tr"),
    ("Hey Halcyon, saat kaç?", "Hey Halcyon, so how'd it go?", 0.05, "saat kaç?", "tr"),
    ("Hey Halcyon, ne bu İstanbul'un population?", "Hey Halcyon, what is the population?", 0.6, "what is the population?", "en"),
    ("Hey Halcyon, benim projeyi", "Show me the errors in my project", 0.6, "Show me the errors in my project", "en"),
    # The large model writes English as English, whatever it is told.
    ("Hey Halcyon, how many pictures are there?", "Hey Halcyon, how many pictures?", 0.0, "how many pictures are there?", "en"),
    ("Halcyon.", "Hey Halcyon.", 0.0, "", "tr"),            # the greeting was heard in one of them only
    ("Hey Halcyon.", "See you", 0.6, "", "tr"),             # a bare call over music
    ("Hey Halcyon, the tea is ready", "Hey Allison, the tea is ready!", 0.6, None, "en"),      # somebody else
    ("Halcyon diye bir program", "A program named Halcyon", 0.6, None, "tr"),
])
def test_in_a_turkish_window_the_surer_text_is_the_request(turkish, english, surer, request_, language):
    heard, request = listen(whisper(turkish, english, surer), None, "tr")
    assert request == request_
    assert heard.language == (language if request else heard.language)


def test_speech_without_the_name_is_written_down_once():
    once = whisper("akşama ne yesek", "Hey Halcyon")
    assert listen(once, None, "tr")[1] is None and once.asked == ["tr"]
    english = whisper("Hey Halcyon, stop", "")
    assert listen(english, None, "en")[1] == "stop" and english.asked == [None]


def test_a_forced_language_is_never_changed():
    ears = whisper("Hey Halcyon, benim projeyi", "Hey Halcyon, show me my project", surer=0.6)
    heard, request = listen(ears, None, "tr", forced=True)
    assert (heard.language, request, ears.asked) == ("tr", "benim projeyi", ["tr"])


def test_awake_a_second_look_never_loses_the_request(loop):
    loop.wake_word, loop.called_in = True, "tr"
    loop._stay_awake()

    def transcribe(audio, language=None, **options):
        text = "Hey Halcyon, stop the music" if language is None else "Hey Halcyon"
        return Transcript(text, language or "en", 1.0, 0, 0)
    loop.transcriber = SimpleNamespace(transcribe=transcribe)
    loop._handle_turn(np.zeros(SAMPLE_RATE, dtype=np.float32), SimpleNamespace(drain=lambda: None))
    assert users(loop) == ["stop the music"]


def test_awake_a_call_taken_for_english_is_written_down_again(loop):
    loop.wake_word, loop.called_in = True, "tr"
    loop._stay_awake()
    ears = whisper("Hey Halcyon, saat kaç?", "Hey Halcyon, so how'd it go?")

    def first_guess(audio, language=None, **options):
        return ears.transcribe(audio, language or "en")
    loop.transcriber = SimpleNamespace(transcribe=first_guess)
    loop._handle_turn(np.zeros(SAMPLE_RATE, dtype=np.float32), SimpleNamespace(drain=lambda: None))
    assert users(loop) == ["saat kaç?"] and ears.asked == ["en", "tr", "en"]


def test_the_setting_reaches_the_microphone_and_never_opens_it():
    loops = []
    session, events, _ = make(voice_loop=lambda h, e: loops.append(FakeVoiceLoop(h, e)) or loops[-1])
    assert session.set_wake_word(True, "tr") and loops == []
    assert session.mic_on()
    assert (loops[0].wake_word, loops[0].called_in) == (True, "tr")
    loops[0].events.emit("on_awake", False)
    assert {"type": "awake", "awake": False} in events
    session.set_wake_word(False, "xx")                # while the microphone is on
    assert (loops[0].wake_word, loops[0].called_in) == (False, None)
    session.mic_off()
    wait_for(events, "mic", count=2)


def test_the_chosen_voice_reaches_the_microphone():
    loops = []
    session, events, _ = make(voice_loop=lambda h, e: loops.append(FakeVoiceLoop(h, e)) or loops[-1])
    assert session.set_voice("female") and not session.set_voice("robot")
    assert session.mic_on() and loops[0].speaker == "female"
    session.set_voice("male")                         # while the microphone is on
    assert loops[0].speaker == "male"
    session.mic_off()
    wait_for(events, "mic", count=2)
