# Halcyon as a product

Where Halcyon stands among local AI apps, what would make someone pay for it, and the order the work should happen in. Written 1 December 2026 from a market scan (sources at the end) and from what this repository has measured.

## The market in one paragraph

Free local chat apps are everywhere:

- **LM Studio:** the easiest start; free but closed source.
- **Jan:** the open-source equivalent.
- **Ollama:** the engine most apps sit on, now with its own desktop app.
- **AnythingLLM and Open WebUI:** chat with your documents.
- **Msty:** a polished multi-model client.

They compete on model management and chat. Tool use through MCP, document Q&A, personas and switching between local and cloud models are becoming standard checklist items. People do pay for local AI when it does one job well and needs no setup:

| Product | What it does | Price |
|---|---|---|
| OfflineVoice | an offline voice assistant | $25, one time |
| Off Grid AI Pro | private dictation | about $40, one time |
| Superwhisper | dictation | $10 a month |
| Bodega One | a local-first coding app | $79–149, one time |

On GitHub there are many "Jarvis" voice assistants built on Ollama, Whisper or Parakeet and Kokoro. They are hobby projects: English-first, unmeasured, and with no setup story.

## What Halcyon has that they do not

1. **It speaks Turkish as well as English.** Recognition, voice and replies all work in both languages, which no listed product does well. Turkish is an underserved market of over 80 million people.
2. **It fits itself to the machine.** It measures free GPU memory, picks the language and speech models that fit, checks after loading that nothing spilled onto the CPU, and steps down if it did. For the window it plans for typing first. Most apps leave this to the user, who usually picks a model that does not fit.
3. **It knows when to ask.** It offers modes (deep, research) and explains the wait before switching. It never claims to have done something a tool did not confirm. Writing, deleting and running commands stay switched off until a confirmation step exists.
4. **Every claim is measured.** There are task benchmarks (41/45 for the 9B model), speech accuracy per setting, latency budgets and 555 tests that need no GPU. This is rare in the category and is the portfolio story.
5. **It is a voice-first assistant with a real window.** Chats are saved, searchable and deleted for real. Replies show which tools they use and can be stopped. It runs fully offline.

## Who would pay, and for what

- **Turkish-speaking students and developers** who want a private assistant that reads their files, writes code and answers in Turkish, without a subscription and without sending their work to the cloud.
- **Privacy-bound professionals** (lawyers, doctors, accountants) whose documents may not leave the machine.

**What they pay for is not the code but the convenience.** That means a one-click installer that downloads the right models with their sizes stated, a signed app that updates itself, and support.

**Suggested model: open core.**
- The repository stays MIT.
- A paid "Halcyon Pro" installer, at a one-time price of around $29–39 (≈ 1 000–1 300 TL), sold on Gumroad or Lemon Squeezy.
- Pro adds automatic setup and updates, the deep-mode packs set up for you, the coming confirmation layer and plugins, and priority fixes.

The price sits next to the one-time local tools above, and well under a year of any subscription.

## The order of the work

### Now: finish the product core

- [x] Saved chats, search, settings, stop button, tool activity, Markdown with tables and links.
- [x] A launcher that finds a Python with the requirements (the machine now has three).
- [x] **Measured free memory with a model still loaded.** Ollama leaves the runner's own memory out of what it lists: 0.66-0.98 GB per model, measured. The planner now counts it, so a restart with the 9B still loaded plans like a cold start (docs/UI.md).
- [x] **Attach a file to a message.** Dropping files on the window puts their paths in the message, and the file tools read them: 20 of 20 turns, measured ([docs/UI.md](UI.md#attaching-files)).
- [x] **A mode switch in the header.** Clicking the mode chooses general, deep or research mode and says first how long it takes ([docs/UI.md](UI.md#choosing-the-mode)).
- [x] **Export a chat as Markdown** ([docs/UI.md](UI.md#past-conversations)).

### Next: the differentiators

- [x] **Confirmation layer and audit log.** Show what will be written, deleted or run and wait for a yes, by voice or by click, and keep a log the user can read ([docs/UI.md](UI.md#asking-before-a-change)). This unlocks file editing and commands, and with them the coding assistant: read a project, change it, run its tests.
- [x] **Persistent memory.** Facts the user chooses to keep ("my thesis is about...", "I use Python 3.10"), stored locally, visible and deletable in settings. Search by meaning was left out: the whole list fits in every request (docs/UI.md).
- [x] **Projects.** A folder per project: its chats, its files as context, its own instructions ([docs/UI.md](UI.md#projects)). This is the Claude Code and Cursor idea, kept local and spoken.
- [ ] **Wake word** ("Hey Halcyon"), so the microphone can stay on without replying to the room. A setting: it works close to the microphone and across a quiet room, and hears about three Turkish calls in four in strong noise ([docs/VOICE.md](VOICE.md#answering-only-after-hey-halcyon)).
- [x] **MCP client**, so the tools that already exist for other apps work here too: programs on this computer, each call allowed on a card ([docs/UI.md](UI.md#connected-programs-mcp)).

### Before anything is sold: the licences

Until 31 December 2026 the voices could not be sold: Piper's are CC BY-NC-SA 4.0 (non-commercial), and its engine is GPL. Supertonic 3 replaced both. Its OpenRAIL-M licence allows commercial use, but the customer has to accept its use restrictions, and one of them touches a plan of ours: the voice may not interpret medical results ([docs/LICENSES.md](LICENSES.md#the-voices-use-restrictions)).

- [x] **Replace the voices.** Supertonic 3, on the processor, so it takes nothing from the 8 GB budget ([docs/VOICE.md](VOICE.md#the-voice)).
- [ ] **Pass the voice's use restrictions on** in the terms a customer accepts, with a copy of the licence, as it requires.
- [ ] **Recheck the licence of every model and dependency the paid installer ships or downloads.** For example, the Qwen and Gemma model licences.

### Then: shipping it

- [x] **A packaged Windows installer.** PyInstaller bundling torch is reported at 3–4 GB, so `HalcyonSetup.exe` is a small program (0.4 MB) that sets up its own Python environment and downloads the models after asking, with their sizes stated ([docs/INSTALL.md](INSTALL.md)).
- [ ] **Code signing, auto-update and crash reports** (crash reports opt-in and local first).
- [ ] **A landing page** with a demo video, the benchmark numbers and the privacy promise.
- [ ] **More voices** (Supertonic 3 has eight more; Chatterbox Multilingual, MIT, lists Turkish), echo cancellation and speaker verification.

## For the portfolio

The story is engineering judgement, not features:

- a planner calibrated against measured spills;
- a benchmark that went from 14 to 41 out of 45 by fixing what it showed;
- a speech model trade-off decided by numbers (13.5 s per sentence on the CPU ruled one option out);
- an external reviewer's findings each pinned by a test that fails on the old code;
- deletion that is checked by reading the file back.

The docs folder is the evidence: TOOLS.md, VOICE.md, MODES.md, MODEL_SELECTION.md and UI.md.

## Sources

Market scan, December 2026. These are mostly comparison blogs and vendor pages, and their prices change:

- [openalternative.co — local LLM tools compared](https://openalternative.co/blog/best-local-llm-tools)
- [innerzero.com — local AI assistants compared](https://innerzero.com/blog/local-ai-assistants-compared-2026)
- [nesyona.com — local and self-hosted AI compared](https://nesyona.com/articles/best-local-self-hosted-ai-2026)
- [promptquorum.com — local LLM frontends](https://www.promptquorum.com/local-llms/best-local-llm-frontends)
- [unstore.io — local LLM agents on the desktop](https://unstore.io/discover/best-apps-for-local-llm-agents-desktop/)
- [offlinevoice.com](https://offlinevoice.com/)
- [Off Grid AI — dictation apps compared](https://getoffgridai.co/articles/handy-vs-voiceink-vs-superwhisper-vs-off-grid-ai-2026-private-dictation-into-any-app-compared/)
- [Bodega One — local AI IDEs](https://www.bodegaone.ai/blog/best-local-ai-ides-2026)
- [cwilson-111/jarvis](https://github.com/cwilson-111/jarvis)
- [teonett/JarvisAi](https://github.com/teonett/JarvisAi)
- [pywebview — freezing guide](https://sources.debian.org/src/python-pywebview/6.1%2Bdfsg-1/docs/guide/freezing.md)
- [PyTorch forum — PyInstaller size with torch](https://discuss.pytorch.org/t/how-to-reduce-the-size-of-the-pytorch-package-after-using-pyinstaller-with-d-option-resulting-in-a-3gb-size-for-the-torch-file/194822)
