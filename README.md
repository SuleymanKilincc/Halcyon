# Halcyon

[![tests](https://github.com/SuleymanKilincc/Halcyon/actions/workflows/tests.yml/badge.svg)](https://github.com/SuleymanKilincc/Halcyon/actions/workflows/tests.yml)

**A fully local, voice-driven AI assistant.** You speak, it answers out loud — in Turkish or English — and nothing leaves your machine.

Halcyon listens continuously, notices when you stop talking, transcribes your speech, thinks with a local language model, can call tools on your computer, and starts speaking its answer before it has finished generating it. You can interrupt it mid-sentence. It detects whether your laptop's discrete GPU is available and picks a matching set of models on its own.

![Halcyon's window in its dark theme: it has read two files of a project and lists the two wrong sensor readings in a table](docs/images/window-answer.webp)

![Halcyon's window in its light theme: before it creates a file it shows the new content and asks for permission](docs/images/window-asks-first.webp)

<sub>Answering about a small sample project on an RTX 4060 Laptop GPU.</sub>

**Why "Halcyon"?** It is pronounced *HAL-see-un*. In Greek myth the halcyon is a bird that calms the sea, and "halcyon days" means a calm, peaceful time, which is the manner the assistant aims for. The project was called Jarvis until October 2026.

## Highlights

- **100% local speech pipeline** — speech recognition, language model and speech synthesis all run on-device. No cloud APIs, works offline (web search excepted).
- **Streaming responses** — the first sentence is spoken as soon as it is generated, instead of waiting for the full answer.
- **Barge-in** — talk over Halcyon and it stops speaking immediately.
- **Turkish and English** — the language is detected per utterance, and each sentence of a reply is read by the voice of its own language.
- **Does not answer noise** — room noise, breathing and keyboard clicks no longer come out as *"Thank you."*, and speech too garbled to understand is dropped instead of being acted on. Measured, see below.
- **Tool calling** — reads files a part at a time with line numbers (the end of a long log, PDF and Word included), searches inside files and folders, shows a whole project in one listing, reports system temperatures, and searches the web with links it can open. Measured end to end through its own tool loop, before and after: [docs/TOOLS.md](docs/TOOLS.md).
- **Conversation memory** — follow-up questions like *"how many were there?"* resolve against earlier turns.
- **Remembers what you ask it to** — "remember that I use Python 3.10" is kept for every later chat, after a yes, on this computer only; the settings list every fact and delete it.
- **A window of its own** — saved and searchable chats, a light and a dark theme, Turkish and English, files dropped on it ([docs/UI.md](docs/UI.md)).
- **Asks before it changes anything** — a card shows the file's new content or the exact command, and nothing happens without a yes. Every question and answer is logged on this computer, unless the window was started with `--no-history`.
- **Projects** — a folder, its chats and your own instructions: ask about `notes.txt` without saying where it is, and commands run in that folder.
- **Connected programs (MCP)** — programs that lend their tools to other AI apps can lend them to Halcyon too. Every call is shown first and waits for a click ([docs/UI.md](docs/UI.md#connected-programs-mcp)).
- **Knows its limits** — told exactly which actions are switched off and why, it declines them plainly and offers what it can do; it answers from tool results instead of filling gaps from memory. Measured before and after on 15 requests.
- **Adapts to the GPU** — picks the largest models that fit the card's free memory, checks after loading that nothing spilled onto the CPU, and steps down on its own if it did. Lightweight CPU models when no GPU is available.
- **Modes, with a say in it** — a request is placed by kind and size; when a big coding job or a long story would deserve a larger model, Halcyon says so, names the wait and the reason ("about 30 to 120 seconds, because I have to unload the current model and load the deep one"), and switches only after a yes. Never behind your back. The model behind **deep mode** is chosen from the hardware as a *pack* (Standard or Light), measured on the development card and estimated for others. See [docs/MODES.md](docs/MODES.md).

## Measured performance

Measured on the development machine (AMD Ryzen 7 7735HS, 32 GB RAM, RTX 4060 Laptop GPU with 8 GB VRAM, Windows 11). *First audio* is the time from the moment you stop speaking until you hear the first sound back — the number that decides whether it feels like a conversation.

| | Battery profile (CPU) | Performance profile (GPU) |
|---|---|---|
| Speech recognition | ~500 ms | **234–377 ms** |
| Language model, first token | ~1000 ms | **114–134 ms** |
| **First audio** | best 1.8 s | **1.1–1.6 s** |
| Turkish recognition accuracy | weak (small model) | good |

These were measured with the earlier voice, Piper. The voice since 31 December 2026 needs about 0.4 to 0.7 s more for a short first sentence ([docs/VOICE.md](docs/VOICE.md#the-voice)).

The language model behind the GPU numbers was `qwen3.5:9b`. Since 21 December 2026 it is `mimo-v2.6:9b`, a fine-tune of it; the table has not been measured again with that one.

Reproduce with `python -m bench.latency --llm` — the benchmark synthesises speech and feeds it through the real pipeline, so no microphone is needed. Recognition quality (word error rate in clean, far-field and noisy conditions, and hallucinations on non-speech) is measured with `python -m bench.stt_eval`; results are in [`docs/VOICE.md`](docs/VOICE.md#speech-recognition-quality).

## How it works

```mermaid
flowchart TD
    MIC["Microphone<br/>16 kHz, 32 ms frames"] --> VAD["Silero VAD<br/>detects start / end of speech"]
    VAD --> STT["faster-whisper<br/>speech → text + language"]
    STT --> LLM["Local model via Ollama<br/>streams the answer token by token"]
    LLM <--> TOOLS["Tools<br/>files, system stats, web"]
    LLM <--> MEM["Memory<br/>last 8 turns"]
    LLM --> SPLIT["Sentence splitter<br/>releases each finished sentence"]
    SPLIT --> TTS["Supertonic 3<br/>text → speech"]
    TTS --> SPK["Speaker"]
    VAD -.->|"speech start: wake the GPU"| LLM
    VAD -.->|"you talk over it: stop playback"| SPK
```

1. **Voice activity detection** decides when you started and stopped talking. No push-to-talk button: 480 ms of silence ends a turn.
2. **Speech-to-text** transcribes the utterance and detects its language.
3. **The language model** answers, calling tools when needed, with the recent conversation as context.
4. **The sentence splitter** hands each completed sentence to the speech synthesiser while the rest of the answer is still being generated.
5. **Text-to-speech** plays it back. The microphone keeps listening, so you can interrupt.

### Adapting to the GPU

Halcyon runs two models on the same card — Whisper for speech and a language model through Ollama — and the right pair depends on how much memory is free. A fixed rule cannot serve both a 4 GB and a 32 GB card: the first overflows, the second sits mostly idle. So the choice is made in two layers:

```mermaid
flowchart TD
    START([Halcyon starts]) --> CUDA{CUDA available?}
    CUDA -- no --> OFF{"Discrete GPU present<br/>but switched off?"}
    OFF -- yes --> WARN["CPU profile + a hint<br/>to re-enable the GPU"]
    OFF -- no --> BAT["CPU profile<br/>Whisper base + qwen3.5:2b"]
    CUDA -- yes --> FREE["Read free VRAM<br/>(nvidia-smi)"]
    FREE --> PLAN["Plan: best configuration whose<br/>measured memory fits"]
    PLAN --> LOAD["Load the language model"]
    LOAD --> ASK{"Ask Ollama: is all of it<br/>on the GPU?"}
    ASK -- yes --> RUN([Run])
    ASK -- "no, it spilled" --> DOWN["Unload, step down<br/>one configuration"]
    DOWN --> LOAD
```

1. **Plan.** Every component's memory use was measured (`python -m bench.vram`), and the planner picks the best configuration that fits the card's *free* memory, from a ladder ordered by preference: a larger language model first, then the large Whisper (the small ones are poor at Turkish), then a longer context.
2. **Verify.** Ollama keeps more headroom than the sizes it reports, and how much is not documented — so a plan can fit on paper and still spill. After loading, Halcyon asks Ollama how much of the model actually landed on the GPU, and steps down if any of it spilled. This is what makes it correct on cards that were never tested: forced onto a configuration known to spill on the 8 GB card, it detected *"only 84% on the GPU"* and stepped down on its own.

What the planner chooses for typical cards (free memory after the desktop's share):

| Card | Language model | Context | Speech model |
|---|---|---|---|
| RTX 3050, 4 GB | qwen3.5:2b | 8k | Whisper small |
| RTX 3060 Laptop, 6 GB | qwen3.5:4b | 8k | Whisper large-v3-turbo |
| **RTX 4060 Laptop, 8 GB** | **mimo-v2.6:9b** | **8k** | **Whisper large-v3-turbo** |
| RTX 3060 / 4080, 12–16 GB | mimo-v2.6:9b | 32k | Whisper large-v3-turbo |
| RTX 4090 / 5090, 24–32 GB | qwen3.5:27b | 32k | Whisper large-v3-turbo |

Only the 8 GB configuration (bold) has been run end to end. The others are the planner's choices from measured component sizes; the 27B figures are estimates because that model has not been downloaded on the development machine, and the verification step corrects any of them on real hardware. If a better model would fit but is not installed, Halcyon uses the best installed one and says which to pull.

On laptops the discrete GPU can also be powered off entirely (for example in an "Eco" GPU mode). Python's usual hardware queries then report *no GPU at all*. Halcyon asks Windows directly (`Get-PnpDevice`), which tells *"installed but disconnected"* apart from *"absent"*, so it explains why it is on the CPU instead of silently degrading.

## Engineering notes

A few problems that shaped the design. Details and raw measurements are in [`docs/VOICE.md`](docs/VOICE.md).

- **A bigger context window was slower, until it was measured again.** At a 16k-token context the 9B model first did not fit in 8 GB of VRAM; Ollama placed 16% of it on the CPU, which dragged every token down to CPU speed. Three months later, with a text-only copy of the model and a newer Ollama, 16k fits beside the large Whisper with the same tool score (39/45) and latency, and a long conversation no longer has to be read again every turn (0.6 s against 3.2 s). Measurements age: the planner's tables are re-measured, not trusted.
- **The benchmark said 140 ms, real use said 2.2 s.** Both were right. The benchmark sent requests back to back; a person pauses to speak and listen, and in that gap the laptop GPU drops into a low-power state that costs ~2 s to leave. The fix moves the wake-up to the moment you *start* speaking, so it overlaps with time that is already being spent.
- **Making the speech benchmark reproducible took three fixes.** Two runs of the same settings disagreed by over 10 points of error rate. The causes: Piper synthesises speech with deliberate randomness, so the test audio itself changed between runs; Whisper retries noisy audio with random sampling; and the background noise depended on the order clips were generated in. With all three pinned, two runs now produce identical tables — and one earlier conclusion reversed: re-decoding misdetected audio in Turkish, which had looked neutral, actually made it worse.
- **GPU speech recognition worked by accident.** faster-whisper finds NVIDIA's cuBLAS library only if something has already loaded it, and PyTorch happened to be imported first. Measuring Whisper's memory in isolation crashed with *"cublas64_12.dll is not found"*. The dependency is now explicit instead of depending on import order.
- **The measuring tool was measuring itself.** An early benchmark reported a near-identical ~3.7 s on every input. It was abandoning each response stream after the first sentence while the server kept generating, so every measurement queued behind the previous one. Suspiciously uniform numbers turned out to be the clue.

## Tech stack

| Layer | Technology |
|---|---|
| Language model | [Ollama](https://ollama.com) serving `mimo-v2.6:9b`, or `qwen3.5` (2B / 4B) on smaller cards ([why](docs/MODEL_SELECTION.md#mimo-as-the-everyday-model-21-december-2026)) |
| Speech-to-text | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2) |
| Voice activity detection | [Silero VAD](https://github.com/snakers4/silero-vad) |
| Text-to-speech | [Supertonic 3](https://huggingface.co/supertone-oss-archive/supertonic-3) (ONNX Runtime), a male and a female voice |
| Audio I/O | sounddevice (PortAudio) |
| GPU | PyTorch + CUDA 12.6 |
| Text agent | LangChain / LangGraph |
| Desktop UI | [pywebview](https://pywebview.flowrl.com) over the system's web view; plain HTML, CSS and JavaScript |
| Storage | SQLite (through SQLAlchemy in the text agent) |

Python 3.10 to 3.12; setup prefers 3.12 ([docs/INSTALL.md](docs/INSTALL.md)). It does not install on 3.13 yet.

## Install

**Windows 10 or 11:** download **`HalcyonSetup.exe`** from [Releases](https://github.com/SuleymanKilincc/Halcyon/releases) and double-click it. It is under 1 MB. It puts Halcyon in your user folder, needs no administrator rights, and can be removed under Settings > Apps. Windows may warn that the publisher is unknown, because the file is not signed: [what that means and how to check it](docs/INSTALL.md#windows-says-the-publisher-is-unknown).

**From the source:** clone the repository and double-click **`install.bat`**.

Both run the same setup. It finds or installs Python, reads the graphics card, shows every download with its size and asks before fetching any of them, then sets up its own Python environment, Ollama, the language model the card can run and the speech models, and adds a Halcyon shortcut to the Start menu and the desktop. Running it again repairs or updates. See [docs/INSTALL.md](docs/INSTALL.md).

## Usage

```bash
start_halcyon.bat                   # Windows launcher: checks Python, dependencies and Ollama, then runs the line below
python -m voice.cli --info          # show detected hardware and the chosen profile
python -m voice.cli                 # echo mode: test your microphone and speakers, no LLM
python -m voice.cli --llm           # talk to Halcyon
python -m voice.cli --llm --profile battery   # force the CPU profile
python -m voice.cli --text          # type instead of speaking: no microphone, nothing played
python -m ui                        # the same assistant in a window, with saved chats (start_halcyon_gui.bat); see docs/UI.md
python -m voice.cli --llm --no-modes # never offer to switch to deep or research mode
python -m voice.cli --llm --profile gpu-4b-8k # force a specific GPU configuration
python -m voice.cli --devices       # list audio devices, then pass --input / --output
```

Then just talk. There is no button.

## Tests

```bash
pip install -r requirements-test.txt
pytest
```

More than a thousand tests, about a minute, and **no microphone, GPU or Ollama server required**: the hardware and the model server are replaced by fakes, so what gets tested is the project's own logic — sentence splitting, profile selection, the VRAM planner (including what it would choose for cards from 4 to 32 GB), the spill-and-step-down loop, the end-of-speech state machine, the tool-calling loop and conversation memory, and the mode rules and switching conversation. They run on every push on Ubuntu and Windows via GitHub Actions.

The tests were checked by deliberately breaking the code: a one-character change to a threshold, and reverting a past bug fix, each turned exactly the right test red.

## Project structure

```
core/               hardware detection, VRAM planner, placement check, LLM client, voice tools, modes (rules + conversation), model packs, file and web tool logic
voice/              the speech pipeline: VAD, STT, TTS, audio I/O, turn state machine, CLI
bench/              latency, recognition quality, honesty about capabilities, memory per model, code and world-keeping evaluations for the deep-mode models, technical tasks through the tool loop
tests/              automated tests (pytest)
scripts/manual/     interactive checks that need a human (audio, windows, keyboard input)
installer/          setup (install.bat): the plan from the card and the downloads with their sizes, then each step, skipped when done
tools.py            tool implementations (files, terminal, web, browser, archives, hardware)
agent.py            text-mode agent with the full tool set (LangGraph); its model is set in config.py
ui/                 the window (python -m ui): session logic, saved chats, the pywebview bridge, the page
gui.py              legacy desktop UI from before the current voice pipeline
database.py         SQLite session storage
docs/               VOICE.md (pipeline + measurements), MODES.md (deep / research modes, packs, measurements), MODEL_SELECTION.md (how the models were chosen, and what the evidence does not show), TOOLS.md (the file and web tools, measured before and after), LICENSES.md, MEMORY.md (embedding model choice); archive/HISTORY.md (how the project got here)
```

## Limitations

Stated plainly, because they matter if you try it:

- **Developed and tested on Windows 11 only.**
- **Changes are confirmed first.** In the window, creating, changing and deleting files asks first, on the screen or out loud, and is logged ([docs/UI.md](docs/UI.md#asking-before-a-change)). Answering out loud has not been tried with a live microphone yet. Commands are run the same way, after a click on a card that shows the exact command ([docs/UI.md](docs/UI.md#running-commands)). The terminal voice loop keeps these tools off. Downloads (public internet only, never over a file) and archives (only into a new folder, refusing names that leave it) are asked the same way ([docs/UI.md](docs/UI.md#downloading-and-extracting)). Driving a browser stays off everywhere.
- **No echo cancellation** — use headphones.
- **The configuration is chosen once at startup.** Unplugging mid-session does not switch it.
- **Only the 8 GB GPU configuration has been run end to end**; the others are planned from measured sizes and verified at load time.
- **Mixed-language sentences** (Turkish with English terms inside one sentence) are transcribed as a single language.
- **Only the window saves conversations**, spoken ones included. The terminal voice loop forgets them when it closes.
- A 9B local model is far weaker than frontier cloud models at multi-step reasoning, and can make things up.
- **The voice is synthetic, and its licence forbids some uses** (OpenRAIL-M): among them medical advice, reading medical results, imitating a person, and publishing its speech without saying that a machine made it. The list is in [docs/LICENSES.md](docs/LICENSES.md#the-voices-use-restrictions).

## Roadmap

Ordered by what unlocks the most next. Nothing here is promised for a date; items move up when the one before them is measured and tested. Where this is going as a product (the market, who would pay, licences to sort out first) is in [docs/PRODUCT.md](docs/PRODUCT.md).

**Next**
- [ ] **Wake word** ("Hey Halcyon") so it only listens when addressed. A setting does this: with synthetic voices it hears most Turkish calls from across a room and about three in four in strong noise. In one real voice, 29 recordings, it heard 20 of 20 calls and never woke to the rest ([measured](docs/VOICE.md#answering-only-after-hey-halcyon)).
- [ ] **Spoken confirmation layer + audit log.** Done in the window for the file tools: a card asks before a file is written or deleted, and `audit.jsonl` records each question, answer and result ([docs/UI.md](docs/UI.md#asking-before-a-change)). A spoken turn reads the question out and takes a spoken yes. Commands and downloads run after a click, never on a spoken yes; archives are extracted after a yes like a file change. Still to come: driving a browser.
- [ ] **Long scenarios and more machines.** Deep mode and its two packs exist and are measured on one machine ([docs/MODES.md](docs/MODES.md)); a story that runs for hours needs a persistent world file kept outside the chat context, the packs for smaller and larger machines are estimates until someone runs them, and spoken code needs a screen channel so it can be shown while the voice describes it.
- [ ] **Faster tool turns.** Tool-using replies currently take 3-4.5 s to first audio; speaking a short acknowledgement while the tool runs hides most of it.
- [x] **Easy setup.** `install.bat` checks the GPU, picks the model the window will use, and announces every download and its size before fetching it; `HalcyonSetup.exe` carries it in one small file and removes it again ([docs/INSTALL.md](docs/INSTALL.md)). Still to come: the deep-mode packs at setup, and code signing.

**Then**
- [ ] **Echo cancellation**, so barge-in works without headphones.
- [ ] **Speaker verification:** react to the owner's voice only.
- [x] **More natural voice.** Supertonic 3 replaced Piper on 31 December 2026: a male and a female voice that speak both languages, on the processor ([docs/VOICE.md](docs/VOICE.md#the-voice)).
- [ ] **Better Turkish on battery mode**, where the small recognition model is weakest.
- [x] **Desktop UI** on the new voice pipeline: saved and searchable chats, stop, tool activity, settings, files dropped on the window and read by path ([docs/UI.md](docs/UI.md)).

**Later**
- [ ] **Screen understanding** — the model already supports vision.
- [ ] **Screen control** (click, type), behind the same confirmation layer.
- [ ] **Coding assistant:** read and edit a project, run its tests.
- [ ] **Plugin system** for adding tools.
- [ ] More languages.
- [ ] **Client–server split:** the heavy models as a service (possibly in a container) and a thin client that owns the microphone and speaker.

## License

[MIT](LICENSE) © 2026 Süleyman Kılınç. Third-party models and voices carry their own terms, summarised in [docs/LICENSES.md](docs/LICENSES.md).
