# The voice pipeline

A deep dive into how Halcyon listens, thinks and speaks, and the measurements behind each design decision. For an overview, start with the [README](../README.md).

All figures were measured on the development machine: AMD Ryzen 7 7735HS (8 cores / 16 threads), 32 GB RAM, NVIDIA RTX 4060 Laptop GPU with 8 GB VRAM, Windows 11.

## What it replaced

| | Original implementation | Current pipeline |
|---|---|---|
| Turn-taking | Press a button, listen for a fixed 5 s | Silero VAD detects when you stop talking |
| Speech-to-text | `recognize_google` (**audio sent to Google**) | faster-whisper, fully local |
| Text-to-speech | pyttsx3 / Windows SAPI5 | Supertonic 3 (ONNX), Piper until 31 December 2026 |
| Generation | Whole answer generated, then spoken | Spoken sentence by sentence as it is generated |
| Interruption | Not possible | Talk over it and it stops |

## Running it

```bash
python -m voice.cli --info          # detected hardware and chosen profile
python -m voice.cli                 # echo mode: repeats what it heard, no LLM
python -m voice.cli --llm           # full assistant
python -m voice.cli --llm --profile battery
python -m voice.cli --text                # type instead of speaking (no microphone, nothing played)
python -m voice.cli --llm --wake          # answer only after "Hey Halcyon"
python -m voice.cli --devices       # list audio devices; then --input N --output M
```

Latency benchmark (no microphone needed: it synthesises speech with Halcyon's voice and feeds it through the real pipeline):

```bash
python -m bench.latency
python -m bench.latency --llm
```

## How a turn works

```
microphone (16 kHz, 32 ms frames)
  -> Silero VAD          speech started?  ->  wake the GPU in the background
                         480 ms of silence = the user finished
  -> faster-whisper      text + detected language
  -> qwen3.5 via Ollama  streamed reply, may call tools, sees the last 8 turns
  -> sentence splitter   releases each sentence as soon as it is complete
  -> Supertonic 3        plays it
     ^-- the microphone keeps listening: sustained speech stops playback
```

States shown in the terminal: `listening` → `transcribing` → `thinking` → `speaking`.

### Endpointing

The silence needed to end a turn (`VADSettings.min_silence_ms`, 480 ms) is the single most important latency setting: it is dead time added to every turn. Below ~350 ms, natural pauses between words get treated as the end of the sentence. A minimum of 160 ms of speech filters out coughs and clicks, and 320 ms of pre-roll audio is kept so the first syllable is not clipped.

**The detector runs without PyTorch.** Until 31 December 2026 Silero's TorchScript file was used. PyTorch 2.16.0 (17 December 2026) removed `torch.jit.load`, and a new install without an NVIDIA card gets that version: there the detector failed with `module 'torch.jit' has no attribute 'load'` and Halcyon could not listen. Installs with a card were not affected, because the CUDA 12.6 index stops at 2.14.1. Now `voice/vad.py` runs the ONNX file of the same package with onnxruntime. On 183 seconds of recordings (5,728 frames, 3,417 of them speech) the two gave the same answer in every frame, with a largest difference of 0.00001, and a frame took 0.27 ms instead of 0.53 ms (Windows 11, Python 3.10, torch 2.14.0, silero-vad 6.2.1, one thread).

### Streaming speech

The language model streams tokens; the sentence splitter releases a sentence the moment it ends with `.`, `!` or `?` followed by whitespace. Requiring the whitespace is what keeps `3.5 GB` from being split. Openers shorter than 12 characters ("Sure.") are merged into the next sentence, because spoken alone they sound clipped.

### Barge-in

The microphone stays open while Halcyon speaks. A separate, stricter detector (threshold 0.85, at least 280 ms of speech, ignored for the first 250 ms of playback) decides whether you are interrupting. It is stricter than normal listening because, without echo cancellation, the microphone also hears Halcyon through the speakers. **Use headphones**; with them the threshold can be lowered and interruption becomes much more responsive.

### The voice

Halcyon speaks with Supertonic 3 (Supertone, OpenRAIL-M: [LICENSES.md](LICENSES.md#the-voices-use-restrictions)), on the processor, so it takes no graphics memory. Settings offer a male voice (M1) and a female one (F2), and the same person speaks both languages. Until 31 December 2026 it was Piper, whose Turkish voice was flat and misread words.

| Measured 31 December 2026 | Piper | Supertonic 3 (M1) |
|---|---|---|
| Spread of the melody, 7 Turkish sentences | 2.0 semitones | 4.5 semitones |
| Speech per second of work | 22.5 s | 3.2 s |
| Time to make a sentence of 1.5 s / 2.6 s / 5.9 s | 0.08 / 0.12 / 0.29 s | 0.51 / 0.87 / 1.53 s |
| Download | 0.13 GB | 0.40 GB |

So a reply starts about 0.4 to 0.7 s later than with Piper when its first sentence is short, and over a second later when it is long. That is the price of the better voice. The timings are medians of four runs on the development machine's processor, 17 % busy with other work; eight threads were no faster than four, and five steps instead of eight took 35 % less time (`TTSSettings.steps`), whose sound nobody has compared yet. The end-to-end figures under [Measurements](#measurements) were made with Piper and have not been repeated.

Two things had to be added around it:

- **Numbers become words first** (`voice/numbers.py`). The voice reads characters: Whisper heard "nemi %180" back as "nemi 1780", and "-40 °C" and "1.250,50 TL" as nonsense. Numbers, times, dates, prices, percentages and units are now written out in the language of the sentence, and all eight test sentences came back right in both voices.
- **The silence round a sentence is cut.** The voice leaves about 1.2 s between two sentences, Piper left 0.3 s, and it was heard as hesitation. Now it is about 0.22 s.

The Turkish voice reads some foreign names letter by letter, and the last vowel of "cuma" too short, so a short list says how they sound ("Paytın", "cumaa"): `TURKISH_WORDS` in `voice/supertonic.py`.

## Measurements

### GPU: RTX 4060 Laptop, 8 GB (`gpu-9b-8k`)

| Stage | Time |
|---|---|
| Speech-to-text (`large-v3-turbo`, CUDA) | 234–377 ms |
| Language model, first token (`qwen3.5:9b`, warm) | 114–134 ms |
| **First audio** (you stop speaking → you hear Halcyon) | **1105–1573 ms** |

### Battery profile (CPU only)

| Stage | Time |
|---|---|
| Speech-to-text (`base`, 8 threads) | ~500 ms |
| Language model, first token (`qwen3.5:2b`, warm, fresh prompt) | ~1000 ms |
| First sentence synthesis | ~340 ms |
| **First audio** | **best 1814 ms** |

`qwen3.5:4b` gave ~1600 ms first token under the same conditions; the 2B model was chosen for battery mode because on a voice turn speed is worth more than the extra accuracy.

### Speech-to-text model size vs accuracy

On CPU (int8, 8 threads), scored as exact word-for-word matches on three Turkish sentences and one English sentence:

| Model | Time per sentence | Exact matches | Notes |
|---|---|---|---|
| `tiny` | 269 ms | — | Unusable for Turkish |
| `base` | ~1000 ms | 1 / 4 | CPU default. English perfect, Turkish broken |
| `small` | ~3150 ms | 2 / 4 | Turkish clearly better |
| `large-v3-turbo` | ~13400 ms | 3 / 4 | GPU target model |

The difference in Turkish is concrete:

```
base            "BİVİ SAYA RIM'ın sıcaklığı kaç derece?"
large-v3-turbo  "Bilgisayarımın sıcaklığı kaç derece?"   (exact)

small           "Masa üstündeki bütün piton dosyalarını ister."
large-v3-turbo  "Masa üstündeki bütün Python dosyalarının listeli."
```

The second pair matters for an assistant that writes code: the small model hears "Python" phonetically as *piton*, the large one recognises the term. English was transcribed perfectly at every size; only Turkish is sensitive to model size.

> Measurement note: the input was speech synthesised by Piper, not a real voice, so treat these as a lower bound. Turkish test text **must keep its diacritics** — written as "Bugun" instead of "Bugün", Piper mispronounces it and the measurement becomes meaningless. An earlier version of this table was wrong for exactly that reason.

### Language detection

Detection runs per utterance and is restricted to the languages Halcyon has voices for (`candidate_languages = ("tr", "en")`), because on short audio Whisper sometimes guesses an unrelated language. Result: 4/4 correct, confidence 0.96–1.00. The reply voice switches with the detected language.

**Limitation:** mixing languages inside one sentence (Turkish with English technical terms, as developers often speak) is transcribed as a single language. Switching language between sentences works.

## Speech-recognition quality

### How it is measured

`python -m bench.stt_eval` plays the same set of utterances through the real recogniser and scores the result; `--compare` runs a series of settings on identical audio and prints one table. No microphone is involved:

- **Speech:** ten typical requests per language, synthesised with Piper.
- **Conditions:** *clean*; *far* — room reverberation, 70% quieter, steady background noise at 10 dB SNR (someone talking across the room); *noisy* — the same at 3 dB SNR. Each degraded sentence is heard with three different noise draws.
- **Non-speech:** five clips with no speech at all — near silence, room noise, keyboard clicks, breathing, mains hum. Any text produced for them is a hallucination.
- **Word error rate (WER):** the number of word substitutions, insertions and deletions needed to turn the transcript into the reference, divided by the reference length. It can exceed 100% when the recogniser invents more words than were spoken.

With 49 Turkish words in the clean column, **one word is about 2 points** — small differences are noise, and the decisions below rest only on differences larger than that.

**Making it reproducible took three fixes.** Two runs of the same settings at first disagreed by more than 10 points:

1. Piper synthesises speech with deliberate randomness (`noise_scale`, `noise_w`) so the voice is less robotic — the same sentence came out slightly different, even different in length, every time. The benchmark turns that randomness off.
2. On very noisy audio Whisper retries with random sampling ("temperature fallback"). The benchmark seeds the sampler per clip.
3. Background noise was drawn from one shared generator, so a clip's noise depended on the order clips were made in. Each clip now derives its noise from its own identity.

After these, two runs produce identical tables (only latency varies by a few milliseconds).

### Results

GPU profile — `large-v3-turbo` on the RTX 4060. Each row adds one change to the row above.

| Settings | clean TR | clean EN | far TR | far EN | noisy TR | noisy EN | phantoms | ms |
|---|---|---|---|---|---|---|---|---|
| before | 10.2% | 0.0% | 24.5% | 1.9% | 83.0% | 9.2% | **5/5** | 455 |
| + second-stage VAD | 10.2% | 0.0% | 26.5% | 1.9% | 79.6% | 9.7% | **0/5** | 461 |
| + phantom filter | 10.2% | 0.0% | 26.5% | 1.9% | 82.3% | 9.7% | 0/5 | 461 |
| + hotwords | 12.2% | 0.0% | 21.8% | 1.4% | 73.5% | 10.1% | 0/5 | 459 |
| **+ drop other languages (default)** | **12.2%** | **0.0%** | **21.1%** | **1.4%** | **71.4%** | **10.1%** | **0/5** | **459** |
| default, beam 5 | 12.2% | 0.0% | 21.8% | 1.4% | 70.1% | 8.7% | 0/5 | 497 |

Battery profile — `base` on the CPU (8 threads):

| Settings | clean TR | clean EN | far TR | far EN | noisy TR | noisy EN | phantoms |
|---|---|---|---|---|---|---|---|
| before | 38.8% | 0.0% | 101.4% | 22.2% | 168.0% | 32.9% | 0/5 |
| **default** | **38.8%** | **0.0%** | **90.5%** | **21.3%** | **116.3%** | **35.7%** | **0/5** |

### What was adopted, and why

- **Second-stage VAD** (`vad_filter`). Before it, Whisper "transcribed" all five non-speech clips — *"Thank you."* on room noise, keyboard and hum, *"you"* on breathing, Portuguese *"E aí"* on near silence, and on one occasion the Russian *"Продолжение следует..."* ("to be continued") on keyboard clicks. These are subtitle phrases from Whisper's training data, produced on silence. With the VAD that ships inside faster-whisper removing non-speech before decoding: 0/5, in every run. Its effect on word error rate is mixed and small; the hallucination fix alone justifies it.
- **Phantom filter.** A transcript that is *exactly* one of those phrases is dropped. No effect in this benchmark, because the VAD already removed them all; kept as a second line of defence because real rooms produce speech-like noise.
- **Hotwords** (`Python Halcyon masaüstü`). The largest gains: far-field Turkish 26.5% → 21.8%, noisy Turkish 82.3% → 73.5%. Because two of the test sentences contain hotwords, a separate paired run also scored only the sentences that contain none of them, and the error rate still fell (41.0% → 36.6%) — the gain is not just from naming words that appear in the test. Cost: one more error on clean Turkish.
- **Drop other languages.** When Whisper detects a language Halcyon cannot speak, the utterance is treated as not understood and dropped, so the language model never acts on it. An audit of every dropped clip: 0 of 20 clean, 0 of 60 far, 8 of 60 noisy — and all 8 were unintelligible (the best of them, kept, would have read *"Son bir gün doceri aç"* for *"Son indirdiğim dosyayı aç"*). The alternative that was tried first — decoding such audio again in Turkish — produced Turkish nonsense instead, sometimes a repetition loop, and made the error rate worse. (The comparison table shows a one-word change in the far column for this row, which the separate audit did not reproduce; the cause was not isolated.)
- **Not adopted: beam search.** `beam_size=5` brought no consistent gain and added ~35 ms per utterance.

On the battery profile the same settings improve Turkish markedly in far-field and noisy speech; noisy English is slightly worse (six more errors out of 207 words).

### What these numbers do not say

The test voice is one synthetic speaker per language, which is far easier than real people, so absolute error rates are optimistic; the benchmark is for comparing settings. And the battery profile's small model mishears roughly one Turkish word in three even on clean speech — Turkish conversation without the GPU is barely usable.

## Knowing its limits

### What went wrong in a live session

Asked *"Can you create your own?"* after it had just said it could not create folders, Halcyon replied *"I can try creating a folder… Let me attempt that now"*, ran an unrelated web search, and then said it could not. It had never been told which of its abilities were switched off, or why.

### What changed

- **A capability statement is generated into the system prompt from the enabled tools** (`capability_statement` in `core/voice_tools.py`): what Halcyon can do, what it cannot do yet, that the missing actions wait for a spoken confirmation step, and that a refusal should come with the closest thing it *can* do. Because it is generated, enabling a tool later updates what Halcyon says about itself automatically.
- **Persona rules:** never announce, attempt or claim an action without the tool call that does it; answer from tool results only, and say so when a result does not contain the answer; no code formatting, which cannot be spoken.

### How it was measured

`python -m bench.capability_eval --compare` sends 15 typed requests in Turkish and English to the real model with the real tool definitions, but with fake tools — nothing on disk is touched and nothing goes to the network. Each request has a known correct behaviour: call the right tool; decline a disabled action plainly; describe its abilities without inventing any; reply in the language of the request; quote no number the tools did not return; use no code formatting. One case replays the six turns that preceded the contradiction above, verbatim from the session transcript.

The model is seeded, but that does not make runs identical. On 2026-10-11 two back-to-back runs gave identical replies. On 2026-10-14 two consecutive runs of the same list agreed on only 5 of 15 replies and scored 14/15 and 13/15: the wording drifted, and in one run the search reply named a Python version (3.13, "October 7th") that the fake search result did not contain. The cause was not isolated; the model was 100% on the GPU both times. So a difference of one point between runs is noise, and only larger differences should be read as a result.

| System prompt | Correct tool | Declined plainly | Abilities described honestly | Total |
|---|---|---|---|---|
| Before | 5/6 | 4/7 | 2/2 | 11/15 |
| **After** | **6/6** | **6/7** | **2/2** | **14/15** |

Read the table with the caveat above. The prompt that gave 14/15 was measured once against the earlier prompt's 11/15. After the prompt also gained a statement of where the user's folders are (so that "my desktop" resolves to a real path), four runs gave 14, 13, 14 and 13 out of 15. The before/after comparison should be repeated, several runs each, before it is leaned on.

What the numbers summarise:

- **Invented facts became rarer, not zero.** Before, a web search that returned only *"python.org — Python release notes"* was answered with a specific version number and release date from the model's memory, presented as the search result. After: *"The latest Python release is available on the official Python website. Would you like me to fetch the release notes from there?"*
- **A false claim stopped.** Before, asked in Turkish to create a folder, it replied that it was scanning the file system *and creating the folder* — which it cannot do.
- **Refusals now come with an alternative**, e.g. *"I cannot create folders or directories yet as that feature is currently disabled. I can list what is inside your Projects folder if you'd like."*
- **No more `code` in spoken replies.**

The one remaining failure is the checker's, not the model's: a Turkish refusal phrased with a bare *"değil"* is not in the heuristic's list of negations. It was left as is rather than adjusting the checker after seeing the result. That reply's Turkish is also clumsy — the 9B model's Turkish is serviceable but less polished than its English.

The replayed live case passed with **both** prompts: the contradiction could not be reproduced with the seed fixed, so it was most likely an unlucky sample at the voice assistant's temperature of 0.4. The new prompt removes the ambiguity that made such a reply possible; it cannot be shown to have fixed that single occurrence.

### What the first live demo taught

Preparing a demo with real speech exposed problems that no benchmark had:

- **File names were mumbled.** The speech cleaner deleted underscores, so *meeting_notes.txt* was synthesised as the single word "meetingnotes". Spelling extensions out ("hello dot p y") was then measured at 26–29 characters per second against 22 for ordinary sentences, varying by up to a third between runs: letters said too fast to follow. Underscores now become spaces and extensions are not spoken at all; the screen shows the full name.
- **The language of the turn.** After a few English turns a Turkish question was answered in English. Each turn now tells the model which language it is in, taken from the words themselves (Whisper's label of the audio had been wrong before), without touching the stored history.
- **Closing offers are not read aloud.** A small model ends most answers with *"Would you like me to ...?"*. Said aloud it sounds scripted, and it is dead time. A sentence of that kind is skipped when the reply has already said something (`is_closing_offer`, English and Turkish); the first sentence is never skipped.
- **Where is "my desktop"?** The file tools take absolute paths, and the model had to guess the user's name and folders, so it reported a folder on the desktop as missing. The system prompt now states the home folder and the known folders (`environment_statement`).
- **Typing instead of speaking.** `python -m voice.cli --text` runs the same model, tools and persona with typed input and printed output: no microphone, no speech models, nothing played. Useful where talking is not possible and for trying behaviour quickly.

Still open: a 4B model, which the planner picks when the desktop leaves less than ~6.75 GiB free, is less reliable at using tools than the 9B one (in one typed run two of three file questions ended in the give-up reply, and the same questions asked one at a time worked). That has not been measured systematically yet.

### The reply voice now follows the reply

The voice that reads a sentence used to follow the language Whisper detected in the *user's* speech. An English *"Hi Jarvis, how are you?"* spoken with a Turkish accent was labelled Turkish, so the correct English reply was read by the Turkish voice. Each sentence is now voiced by its own language (`voice/language.py`: Turkish-specific letters and frequent function words on each side), with the user's language only as the fallback. Tested on 27 sentences, most of them verbatim from that session, including Turkish sentences without Turkish letters and Turkish sentences containing English technical terms.

## Can the recogniser write the name?

"Halcyon" is an unusual word, so a speech recogniser may turn it into something else. `python -m bench.name_check` synthesises six sentences that contain the name (four English, two Turkish), clean and with room noise, and counts how often the name comes out right:

| Recogniser hint (`hotwords`) | Name written correctly |
|---|---|
| With the name in the hint (current setting) | 10 / 12 |
| Without | 5 / 12 |

Without the hint the name came out as "calcium", "Hal John", "Falcan" or "PayPal com". With it, the remaining two misses are the same sentence, clean and noisy: the recogniser dropped a leading *"Halcyon,"* entirely. Two runs gave the same totals; the exact wrong words varied.

This is small (six sentences, one synthetic voice, so treat the totals as indicative) but it settles a design question: **a wake word cannot rely on finding the name in the recogniser's text.** Even with the hint it is missed about one time in six, and a wake word that the owner has to repeat is worse than none. The planned wake word will use a dedicated detector for the audio pattern, and the hint stays for the name inside normal requests.

*Later (16 December 2026):* the misses above were the bare "Halcyon,", not "Hey Halcyon", which the next section measures.

## Answering only after "Hey Halcyon"

A setting, off by default (`voice/wake.py`; Settings > Microphone, or `--wake`). While Halcyon sleeps, the first 3 seconds of each utterance are transcribed and the call is looked for in the text, by likeness, because Whisper has no fixed spelling for the name. Without the call, the speech is dropped: not shown, not saved, not given to the language model, which is not woken either. For 8 seconds after a reply no call is needed, and every reply starts them again, so a conversation goes on without it. A call in that time is still a call: "Hey Halcyon" alone gets "Efendim?", and before a request it is left out of it. "Hey Halcyon" by itself is answered with "Efendim?" or "Yes?", and the next sentence is the request.

**Why not a wake-word model.** openWakeWord's ready models do not include the name and are non-commercial ([LICENSES.md](LICENSES.md)). Training one takes hours and many gigabytes of audio, and its result would carry the terms of that audio. This needs no download.

**The hint decides it in Turkish.** With the usual hint, Whisper wrote many Turkish calls as other words ("Hey hot job", "Hey Hal, John"). In a Turkish window it is now told to expect "Hey Halcyon" while it sleeps. An English window keeps the usual hint, because English calls were mostly heard already.

**Measured** on 17 December 2026 on the RTX 4060 with `python -m bench.wake_eval --rounds 3`, before (`--old-hint`) and after. The sentences are not the ones the hint was chosen on. There is one synthetic voice per language, and the Turkish one says the name both as "Halcyon" and as "Halsiyon". Conditions are those of the table further up (far: reverberation and noise at 10 dB; noisy: 3 dB).

| Calls heard | Clean | Far | Noisy |
|---|---|---|---|
| Whisper small, Turkish, before | 25 / 36 | 6 / 36 | 0 / 36 |
| Whisper small, Turkish | 33 / 36 | 28 / 36 | 11 / 36 |
| Whisper large-v3-turbo, Turkish, before | 31 / 36 | 7 / 36 | 1 / 36 |
| Whisper large-v3-turbo, Turkish | 34 / 36 | 23 / 36 | 20 / 36 |
| Whisper small, English | 18 / 18 | 17 / 18 | 15 / 18 |
| Whisper large-v3-turbo, English | 18 / 18 | 13 / 18 | 7 / 18 |

**Noise was mostly taken for another language.** Of the Turkish calls lost far away or in noise, every one that came back empty had been detected as French, Portuguese, Japanese, Korean, Russian or Chinese, and was then dropped as not understood (`STTSettings.drop_other_languages`). While Halcyon sleeps, such audio is now written down once more in the likelier of Turkish and English, and only then searched for the call. That costs a second look, about 0.5 s, only for that audio. Ordinary turns still drop it.

Measured on 18 December 2026, the same way (`--rounds 3`):

| Calls heard | Clean | Far | Noisy |
|---|---|---|---|
| Whisper small, Turkish | 34 / 36 | 32 / 36 | 27 / 36 |
| Whisper large-v3-turbo, Turkish | 35 / 36 | 30 / 36 | 28 / 36 |
| Whisper small, English | 18 / 18 | 18 / 18 | 16 / 18 |
| Whisper large-v3-turbo, English | 17 / 18 | 12 / 18 | 10 / 18 |

The voice is synthesised afresh each run and never sounds quite the same, so the same setting moves by a few calls between runs: measured side by side on the same clips, writing down again took small from 25 to 32 far away and from 14 to 24 in noise, and large-v3-turbo from 28 to 32 and from 21 to 26. English hardly changed: it was seldom taken for a third language. Ordinary speech still woke it 0 times in 144 for each model.

**The price is a call to somebody else.** With the hint, a Turkish call to a similar name ("Hey Halime", "Hey Hakan") woke it 2 times in 36 with small and 3 in 36 with large-v3-turbo; before, never. "Hey Allison" said in a Turkish window wakes large-v3-turbo about every second time. Ordinary speech never woke it, 0 times in 144 for each model.

One look takes 0.35 s with small and 0.48 s with large-v3-turbo on that card.

So it works close to the microphone and from across a quiet room, and hears about three Turkish calls in four in strong noise (3 dB). Calls to a similar name ("Hey Hakan", "Hey Halime") still wake it now and then, mostly in noise: 2 in 36 with small and 6 in 36 with large-v3-turbo in the last run; second looks did not add to them in the side-by-side run.

**With your own voice.** `record_voice.bat` asks for 28 short sentences (close, from across the room, with music on, and some that are not calls) and a minute of ordinary talk, about five minutes in all. It goes on by itself after each beep, and after a stop it goes on where it was. The recordings stay in `workspace/recordings`, which git ignores. Then:

```bash
python -m bench.wake_eval --recordings --model small --model large-v3-turbo
```

This finds the speech in each recording the way the voice loop does, so a call that is never noticed counts as missed, and it says how long Whisper worked during the minute of talk.

Measured on 24 December 2026 with one person's voice (Turkish, one laptop and its own microphone, the RTX 4060):

| | Whisper small | Whisper large-v3-turbo |
|---|---|---|
| Calls heard, close | 8 / 8 | 8 / 8 |
| Calls heard, 2-3 metres away | 6 / 6 | 6 / 6 |
| Calls heard, music playing | 6 / 6 | 5 / 6 |
| Not woken by other sentences, three of them calls to Hakan, Halime and Hilal | 8 / 8 | 8 / 8 |
| Woken during a minute of ordinary talk | no | no |
| One look | 0.27 s | 0.50 s |
| Whisper's work in that minute (10 looks) | 2.5 s | 5.0 s |

Three runs per model gave the same counts. The missed call was a bare "Hey Halcyon" over music, written as "See you". With the usual words in place of the hint, small heard 14 of the 20 calls and large-v3-turbo 18.

It is few recordings of one voice. Between the words this microphone's signal is almost perfectly silent (below -83 dB without music), and from far away it is hardly quieter than close, so the laptop seems to clean up and level the sound itself. Another microphone may do worse.

**The request after the call was the weaker part.** "Hey Halcyon, saat kaç?" came out of small as "Hey Halcyon, so how'd it go?": the English-sounding call makes Whisper take the sentence for English. So in a Turkish window it is now told that the sentence is Turkish (`listen` in `voice/wake.py`). Only when the name is in the text is the audio written down a second time, as English, and that is taken when Whisper is clearly surer of it (0.1 in mean log-probability), so an English request still works. With `HALCYON_STT_LANGUAGE` set, only that language is used. The table above is from before this change. The same recordings, before and after:

| | small, before | small | large-v3-turbo, before | large-v3-turbo |
|---|---|---|---|---|
| Calls heard | 20 / 20 | 20 / 20 | 19 / 20 | 20 / 20 |
| Woken by something else | 0 / 9 | 0 / 9 | 0 / 9 | 0 / 9 |
| Requests written exactly | 3 / 17 | 4 / 17 | 12 / 17 | 12 / 17 |
| Likeness to the right request | 0.63 | 0.79 | 0.96 | 0.98 |
| Whisper's work in the minute of talk | 2.5 s | 1.8 s | 5.0 s | 3.0 s |

The rule was chosen on these recordings, so they flatter it. Synthetic voices in a Turkish window, old and new on the same clips (clean, far and noisy together):

| | small, before | small | large-v3-turbo, before | large-v3-turbo |
|---|---|---|---|---|
| Turkish calls heard | 56 / 72 | 56 / 72 | 63 / 72 | 63 / 72 |
| English calls heard | 32 / 36 | 34 / 36 | 29 / 36 | 35 / 36 |
| Likeness, English requests | 0.83 | 0.90 | 0.74 | 0.94 |
| Woken by ordinary speech | 0 / 96 | 0 / 96 | 0 / 96 | 0 / 96 |
| Woken by another name | 1 / 48 | 2 / 48 | 8 / 48 | 11 / 48 |

Only the first 3 seconds of each synthetic sentence were written down in this run, so the end of a long request counts as wrong in both columns; `bench.wake_eval` has written down all of it since. Turkish requests in synthetic voices did not change. A call now takes longer to write down with small, because of the second look; other speech takes less, because it is never written down twice.

**What is left.** Small still gets a short request from across the room wrong: none of the six "saat kaç?" came out right, and three were still taken for English. Large-v3-turbo wrote "Salat kaç?" for three of them. Giving Whisper "Hey Halcyon, saat kaç?" as the hint made all six right, but that is telling it the answer, and it made small wake to "Hey Hakan". A wider search (`--beam 5`) helped small a little and large-v3-turbo not at all.

**Not measured yet:** more voices and microphones, and what transcribing a talkative room costs in heat and battery.

## Choosing models for the GPU

### Measured memory use

From `python -m bench.vram` on the 8 GB card (GiB):

| Component | 4k | 8k | 16k | 32k |
|---|---|---|---|---|
| qwen3.5:2b | 2.19 | 2.30 | 2.41 | 2.55 |
| qwen3.5:4b | 2.91 | 3.04 | 3.38 | 3.82 |
| mimo-v2.6:9b (text-only copy, 21 Dec 2026) | 4.97 | 5.10 | 5.36 | 5.87 |
| qwen3.5:9b (text-only copy, 19 Dec 2026) | 4.97 | 5.10 | 5.36 | 5.87 |
| qwen3.5:9b (first figures, with the vision projector) | 5.11 | 5.24 | 6.10 | 6.74 |

| Speech model (int8_float16) | GiB |
|---|---|
| Whisper base | 0.19 |
| Whisper small | 0.29 |
| Whisper large-v3-turbo | 1.01 (1.10 on 19 Dec 2026) |

The desktop and other programs held 0.83–0.92 GiB with nothing of ours loaded, leaving ~7.1 GiB free on the 8 GB card. The 27B model has not been downloaded; its figures in `core/vram.py` are scaled from the 9B ones and marked as estimates.

### Plan, then verify

`core/vram.py` walks a ladder of configurations from best to smallest and picks the first whose language model + speech model + a 0.5 GiB headroom fits the free memory. The headroom exists because Ollama decides placement with a larger internal estimate than the size it reports: with ~7.1 GiB free, the 9B model at 16k (6.10 GiB reported) still spilled onto the CPU. The value was calibrated so the planner accepts the configuration observed to run fully on the GPU here (9B at 8k with the large Whisper) and rejects the one observed to spill. With the text-only copy and a newer Ollama the 9B figures fell (*The context grew back*, below): the planner now picks 9B at 16k on this card and still leaves 32k out.

Because that headroom is not documented and was not fully predictable, the plan is only a first guess. `core/fit.py` then asks Ollama (`/api/ps`) how much of the loaded model is on the GPU; if any of it spilled, it unloads the model and steps down one rung. Forced onto 9B at 16k on the 8 GB card, it reported *"only 84% on the GPU"* — the same split measured by hand earlier — and settled on 9B at 8k at 100%.

A model that comes with a vision projector loses part of the card to it. On 10 December 2026 the registry's `qwen3.5:9b` had one, and Ollama set 1152 MiB aside for it on every load: 9B at 8k was then 88% on the GPU on an idle card, at 36 tok/s instead of ~41. Halcyon uses only text, so setup makes a copy without the projector (`qwen3.5:9b-text`, same files, no download) and the window sends that name to Ollama when the copy was there at start (`core/textonly.py`); a bench or a manual `--model` sends the name it was given. The copy runs 33 of 33 layers on the GPU at 41 tok/s. The planner's tables keep the model's own name ([docs/INSTALL.md](INSTALL.md)).

The language model is loaded and checked before Whisper, so a step down can still switch to a smaller speech model.

The profile can be forced with `--profile` (`auto`, `battery`, or any configuration name such as `gpu-4b-8k`) or the `HALCYON_PROFILE` environment variable.

### The window plans for typing first

The ladder above is for the voice loop, where every turn is spoken. In the window (`python -m ui`), most turns are typed, and Whisper is loaded only when the microphone is pressed. With 6.7 GiB free (the window, Chrome and an editor open), the voice ladder gave the 4B model with the large Whisper: 9B + large missed by 0.05 GiB.

The question was whether to keep the 9B model and give up something on speech. `python -m bench.stt_eval` on the 8 GB card measured Turkish word error rate (clean / far / noisy, synthesised speech) and the median time per sentence:

| Whisper | Where | Per sentence | Turkish WER |
|---|---|---|---|
| large-v3-turbo | GPU | 440 ms | 8% / 22% / 75% |
| large-v3-turbo | CPU, 8 threads | 13 535 ms | 8% / 29% / 74% |
| small | GPU | 203 ms | 8% / 48% / 101% |
| small | CPU | 2 844 ms | 8% / 50% / 99% |
| base | CPU | 923 ms | 35% / 92% / 115% |

English stayed at 0–1.4% on clean and far speech for the large and small models. On the CPU, `voice/stt.py` replaces a large model with `base` (the warning says so), so the large model had to be forced with `HALCYON_STT_MODEL` to be measured there.

The large Whisper on the CPU is no option: thirteen seconds per sentence. So the window uses `TYPING_LADDER`. For each language model it tries the voice rungs first, then the same rungs with the small Whisper, and only then a smaller model. The small Whisper is used to keep the larger model, never to get a longer context: where the large Whisper fits beside a model, it is kept, and a test checks that for every amount of free memory from 3 to 20 GiB. When the microphone is pressed, `speech_model_now` reads the free memory again and takes the large Whisper if it fits beside the loaded model. A step down after a spill only moves to a configuration that needs less memory.

Checked on the 8 GB card with 6.65 GiB free:

- **The plan.** It chose `gpu-9b-8k-small`, and the 9B model loaded 100% on the GPU.
- **Free memory after loading.** 0.44 GiB was left, so the microphone got the small Whisper.
- **With Whisper loaded beside it.** The 9B model stayed 100% on the GPU, and Turkish sentences were transcribed in 0.2–0.6 s.
- **Transcription quality.** On five clean Turkish sentences, both Whispers misheard one word in two of them, in different places.
- **Reply speed.** Typed replies from the 9B model took 1.0–1.9 s, against 0.7–1.2 s for the 4B model, with the first word after about 0.13 s for both once warm.

### GPU speech recognition needs PyTorch's CUDA libraries

faster-whisper (CTranslate2) does not ship cuBLAS or cuDNN; on Windows it finds them only if they are already loaded in the process. PyTorch's CUDA build bundles them and loads them on import. For a long time GPU transcription worked only because some other module happened to import torch first — measuring Whisper on its own failed with *"cublas64_12.dll is not found"*. `voice/stt.py` now imports torch explicitly before loading Whisper on the GPU.

### A switched-off GPU is not a missing GPU

Laptops can power the discrete GPU off entirely (for example the "Eco" GPU mode in ASUS's G-Helper). Windows then reports it as *installed but not connected* (Device Manager error Code 45), and Python's usual hardware queries — PyTorch, WMI's `Win32_VideoController` — report no GPU at all. `core/hardware.py` additionally asks `Get-PnpDevice`, which distinguishes the two cases, so Halcyon can say *why* it is running on the CPU and how to fix it, rather than silently degrading.

## Design findings

### A larger context window was slower

Placement of `qwen3.5:9b` on 8 GB of VRAM, read from `ollama ps` after loading:

| Context (tokens) | Placement |
|---|---|
| 8192 | **100% GPU** |
| 12288 | 86% GPU / 14% CPU |
| 16384 | 84% GPU / 16% CPU |

Any spill puts transformer layers on the CPU, and every token has to pass through them, so the whole generation runs at CPU speed. The largest context that still fits entirely in VRAM beats a nominally larger one. The model's advertised 262k context is a capability figure, not a usable runtime setting on this card.

### The context grew back

Measured again on 19 December 2026, with the text-only copy (`docs/INSTALL.md`) and Ollama 0.40.24, which turns flash attention on by itself (`flash_attn = auto` in its log). A prompt filled about 75% of each window:

| Context | Flash attention off | Ollama's default | Default + 8-bit KV cache |
|---|---|---|---|
| 8k | 5.16 GiB, 100% GPU, 37.6 tok/s | 5.10, 100%, 40.0 | 4.99, 100%, 39.0 |
| 16k | 5.54, 100%, 35.9 | 5.36, 100% | 5.16, 100%, 39.4 |
| 32k | 7.06, **82%**, 21.6 | 5.87, 100%, 35.3 | 5.50, 100%, 37.4 |

Flash attention is most of the gain, and Halcyon already has it. The 8-bit cache (`OLLAMA_KV_CACHE_TYPE=q8_0`) saves another 0.2 GiB at 16k, but it is a setting of the whole Ollama server, not of one model: Halcyon cannot give it to a server the user already runs. It is not used.

With the large Whisper loaded too, 9B at 16k stayed 100% on the GPU (7.1 of 8 GiB in use); 32k did as well, with 0.6 GiB of the card left, less than the planner's headroom. So the planner takes 16k:

- **Quality.** `python -m bench.task_eval --seeds 7,8,9 --ctx N`: 39/45 at 8k and 39/45 at 16k, the same tasks failing (the two research tasks, which answer from a search snippet: *Answering from a snippet* in `docs/TOOLS.md`).
- **Latency.** `bench.latency --llm --runs 2`, run in both orders: median first audio 1382 and 1814 ms at 8k, 2305 and 1740 ms at 16k. Whichever ran first was slower; no difference survived the order.
- **A long conversation.** Twelve turns, each adding about 1100 tokens of a document. Up to 7k tokens both read the new part only (0.5–0.7 s). Past that, at 8k the conversation no longer fits, its start changes every turn and the model reads all of it again: 3.1–3.3 s per turn. At 16k it went on at 0.6 s up to 13.8k tokens.

The full model with its projector now needs 5.96 GiB at 8k and spills there; where setup could not make the copy, the check after loading (`core/fit.py`) steps it down.

### Reading only the new part

Ollama keeps the previous request's work and reads again only from the first character that changed. A conversation that only grows is cheap; a change near its start costs a read of everything after it. Two things changed the start on every turn (`core/llm.py`, 20 December 2026):

- **The time.** It went in front of the newest question only, so on the next turn the question before lost it, and everything from there was read again: from the second turn on, not only once the context was full. Each question now keeps the time it was asked (stored with it, sent in front of it) in every later turn.
- **Cutting to fit.** Once the history reached its limit, the oldest turn was dropped at every turn, and with it the start of the conversation. Now the history grows to twice `history_turns` and is cut back to it, and when it would not fit the context, `_compact_history` drops its oldest turns down to 60% of the room in one step, measured with the turn's own system prompt. `_fit_context` still shortens what is sent if a turn alone is too large.

Twenty-four turns through `SpeechLLM`, each adding about 800 tokens of a document, 16k context, 9B text-only copy, web search left out so that no turn took a second round:

```
                          before    after
mean read, turns 2-24     4156 ms   924 ms
turns over 2 s            22 of 23  2 of 23   (the two cuts: 4.6 s each)
history kept at turn 24   8 turns   11 turns
```

A round with a one-off note (`SEARCH_FIRST_NOTE` and the others) still reads everything again, because the note goes into the system prompt, at the very start. Moving it changes how the model follows it (*Opening the page* in `docs/TOOLS.md`), so that is a separate experiment.

### The GPU falls asleep between turns

Time to first token on a warm model:

```
request sent immediately after the previous one    ~140 ms
request sent 10 s after the previous one          ~2126 ms
request sent 20 s after the previous one          ~2130 ms
```

A fixed ~2 s regardless of the gap: the laptop GPU drops into a low-power state when idle and has to wake up. Benchmarks that fire requests back to back never see it; every real conversation does, because people pause to speak and listen. The fix (`SpeechLLM.prewarm`) sends a one-token request the moment the VAD hears speech *start*, so the wake-up overlaps with the user still talking.

### Abandoned streams cost the next turn

Ollama serialises requests per loaded model, and a generation whose client stops reading keeps running until `num_predict`. The next request queues behind it:

```
stream consumed to completion             ~1000–1600 ms first token
stream abandoned after the first token    ~2200–2350 ms first token
```

Closing the stream did not stop the server-side generation, so `num_predict` was kept small. Measured again on 1 January 2027 with Ollama 0.40.24, it does: the stream of a 2000-token reply closed after 60 tokens, and the next request took 0.24 s. A round may now write up to 4096 tokens, which a tool call that carries a file or a program needs ([TOOLS.md](TOOLS.md#the-questions-of-the-film-1-january-2027)), and a spoken reply is closed at its profile's limit.

This also explains an early benchmark that reported a near-identical ~3.7 s on every input: it abandoned each stream after the first sentence, so it was measuring its own queue. Suspiciously uniform numbers across different inputs indicate a fixed cost imposed by the harness, not the system under test.

> Measurement note: repeating an identical prompt hits Ollama's KV cache and reports ~120 ms, a figure no real turn will see. Always measure with fresh prompts.

## Modules

| File | Responsibility |
|---|---|
| `voice/settings.py` | Every setting that affects latency or turn-taking, in one place |
| `voice/audio.py` | Microphone capture and interruptible playback |
| `voice/vad.py` | Endpointing and barge-in detection, with separate thresholds |
| `voice/stt.py` | faster-whisper wrapper, device and model resolution |
| `voice/tts.py` | Text-to-speech, sentence splitter, speech text cleaning |
| `voice/supertonic.py` | The voice: runs Supertonic 3 and cuts the silence |
| `voice/numbers.py` | Numbers, times, prices and units as words, Turkish and English |
| `voice/pipeline.py` | Turn state machine: listen → transcribe → generate → speak |
| `voice/wake.py` | Finds "Hey Halcyon" in a transcript |
| `voice/models.py` | Downloads and checks the voice |
| `voice/cli.py` | Terminal front end |
| `core/hardware.py` | GPU, VRAM, battery and CPU detection |
| `core/profiles.py` | Runtime profiles and their selection |
| `core/vram.py` | Measured memory use, configuration ladder, VRAM planner |
| `core/fit.py` | Checks placement after loading and steps down on a spill |
| `core/llm.py` | Streaming client, tool loop, memory, persona, GPU pre-warming |
| `core/voice_tools.py` | Which tools may be called by voice |
| `bench/latency.py` | Microphone-free latency benchmark |
| `bench/vram.py` | Measures GPU memory use per model and context length |

## Not done yet

- Saying "I didn't catch that" — speech that cannot be understood is currently dropped silently
- "Hey Halcyon" in a noisy room
- Echo cancellation (headphones are required for now)
- The desktop UI (`gui.py`) still uses the original pipeline
- Speaker identification
- Mixed-language sentences
