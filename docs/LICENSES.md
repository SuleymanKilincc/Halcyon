# Licenses of what Halcyon uses

Halcyon's own code is [MIT](../LICENSE). It is a personal, non-commercial project, and everything it uses is free for that. Some of the parts it depends on carry stricter terms, which would matter to anyone who wanted to use Halcyon commercially or ship it as a bundled installer. They are listed here with the evidence, so nobody has to find out the hard way.

Checked on 2026-10-11 against each component's own license file, package metadata or model card (sources at the end). This is not legal advice.

**The repository contains no third-party model weights or voices.** Models are downloaded by the user from their original sources and are git-ignored, so Halcyon redistributes none of them.

## Code

All direct dependencies in `requirements.txt` are MIT, BSD or Apache-2.0 except one:

| Package | License | What it means |
|---|---|---|
| `py7zr` (archive extraction) | LGPL-2.1-or-later | Used as a normal library; no obligation beyond keeping it replaceable. |

`piper-tts` (**GPL-3.0-or-later**) was the second until 31 December 2026. It is no longer installed; only the benchmarks that speak with Piper need it (`bench/`).

## Models and voices

| Component | License | Used for | Note |
|---|---|---|---|
| Whisper `large-v3-turbo` (faster-whisper conversion) | MIT | Speech recognition | |
| Silero VAD | MIT | Detecting speech | |
| `qwen3.5` (2B / 4B / 9B, via Ollama) | Apache-2.0 | The language model | |
| `gemma4:26b-a4b`, `gemma4:e4b` (via Ollama) | Apache-2.0 | Deep mode ([MODES.md](MODES.md)) | Checked 2026-11-25 from the license text Ollama ships with each model. The earlier Gemma models were under the custom Gemma Terms; these two are not. |
| `embeddinggemma` | Gemma Terms of Use | Planned memory search | Permits commercial use, but with use restrictions and terms that must be passed on if the model is redistributed. Not an open-source license. |
| `bge-m3` | MIT | Planned memory search (alternative) | See [MEMORY.md](MEMORY.md) |
| Supertonic 3 (voices M1 and F2) | **OpenRAIL-M** (code of the maker's example: MIT) | The voice, Turkish and English | Commercial use is allowed, with use restrictions that must be passed on: [below](#the-voices-use-restrictions). |
| Piper voices `tr_TR-dfki-medium`, `en_US-ryan-medium` | **CC BY-NC-SA 4.0** | Benchmarks only | Non-commercial; adaptations must be shared alike. |
| openWakeWord (code) | Apache-2.0 | Not used (considered for the wake word) | |
| openWakeWord pre-trained models | **CC BY-NC-SA 4.0** | Not used (considered for the wake word) | Its authors say this is because some training data has restrictive licenses. The license of a model *you* train is not stated by the project. |

## What the installer fetches

Rechecked on 2026-12-18 for the roadmap item "the licence of everything the installer ships or downloads". `HalcyonSetup.exe` contains none of these: each comes from its own source when the user agrees, so Halcyon redistributes none of them. That matters for a paid product, but it is not a free pass: anything the setup fetches on its own is still part of what the customer gets.

| What | From | Licence | Status |
|---|---|---|---|
| Python 3.12 | winget (python.org) | PSF License | Permissive. |
| Ollama | winget | MIT | Permissive. |
| Edge WebView2 Runtime | Microsoft (usually already in Windows 11) | Microsoft's runtime licence | Made to be used by any app. |
| `torch` 2.14 (cu126 or CPU) | download.pytorch.org | BSD-3-Clause and the licences of its parts | **Carries NVIDIA's CUDA and cuDNN libraries** (`cudart64_12.dll`, `cublas64_12.dll`, `cudnn64_9.dll`...) under NVIDIA's own terms, and the wheel holds no NVIDIA licence file. Fetched from PyTorch, not shipped by Halcyon. |
| The other packages `requirements.txt` pulls in | PyPI | MIT, BSD, Apache-2.0, ISC or PSF, except the rows below | Read from each installed package's metadata (all of them, not only the direct ones). |
| `py7zr`, `pyppmd`, `pybcj`, `inflate64`, `multivolumefile` | PyPI | LGPL-2.1-or-later | Used as libraries, unchanged. |
| `certifi`, `tqdm`, `orjson` | PyPI | MPL-2.0 (with MIT or Apache for the last two) | File-level copyleft; unchanged, so nothing to do. |
| `av` (PyAV, needed by `faster-whisper`) | PyPI | BSD-3-Clause for PyAV; **the FFmpeg inside its Windows wheel** | FFmpeg reports `LGPL version 3 or later` and was built without `--enable-gpl`, but the wheel also carries `libx264` and `libx265`, which are GPL. A fork offers LGPL-only wheels ([WyattBlue/pyav](https://github.com/WyattBlue/pyav)). **No longer installed** (from 2026-12-18): setup installs faster-whisper without its requirements (`requirements-no-deps.txt`), and `voice/stt.py` stands in for PyAV, which only decodes audio files Halcyon never gives Whisper. Checked with PyAV blocked: the GPU Whisper still heard the call. An environment set up before keeps it, unused. |
| `clr-loader` (needed by `pywebview`) | PyPI | not stated in its metadata | **Open.** |
| `rarfile` | PyPI | not installed on the development machine | **Open.** |
| Whisper `base`, `small` | [Systran](https://huggingface.co/Systran/faster-whisper-small) | MIT (model card) | Conversions of OpenAI's Whisper, which is MIT. |
| Whisper `large-v3-turbo` | mobiuslabsgmbh | MIT | As above (Models). |
| `mimo-v2.6:9b` | Ollama | MIT | Read from `ollama show --license` on this machine, which quotes Xiaomi's model card. A fine-tune of Qwen3.5-9B, which is Apache-2.0. |
| `qwen3.5:9b` | Ollama | Apache-2.0 | Read from `ollama show --license` on this machine. |
| `qwen3.5:2b`, `4b`, `27b` | Ollama | Apache-2.0 expected | **Not checked:** not installed here, and the check reads the licence Ollama ships with the model. |
| Supertonic 3 | [Supertone's archive](https://huggingface.co/supertone-oss-archive/supertonic-3), a fixed revision, each file checked against its SHA-256 | **OpenRAIL-M** | As above (Models). Its licence text is downloaded next to it (`models/supertonic-3/LICENSE`). |

**So, before anything is sold:** the voice's use restrictions have to be in the terms the customer accepts, and there are two open questions above: `clr-loader` and `rarfile`. PyAV, with its x264 and x265, is no longer installed. The 2B, 4B and 27B models need `ollama show --license` once they are here. NVIDIA's terms come with the PyTorch download; a product that installs it for the customer should say so.

## The voice's use restrictions

Read from the licence of Supertonic 3 on 31 December 2026. Whoever uses the voice agrees not to use it for the 13 purposes in its Attachment A. The ones that a Halcyon user or this project could meet:

- **(l)** "To provide medical advice and medical results interpretation": Halcyon must not read an explanation of a lab result aloud with this voice. If that feature is built, its answers stay on the screen or use another voice.
- **(e)** Publishing what it says without stating that a machine made it. A video with this voice has to say so.
- **(g)** Imitating a real person without their consent.
- **(c), (f)** False information meant to harm, defamation and harassment.
- **(h), (m)** Fully automated decisions about someone's rights, and use in justice, police, immigration or asylum processes.

The licence asks whoever passes the model on to pass these restrictions and a copy of the licence on with it. Halcyon does not contain the model: setup downloads it from its maker, licence included. It claims no rights in the speech itself.

## What this means in practice

- **Using Halcyon yourself, or as a portfolio project: no problem** within the voice's use restrictions.
- **A commercial product** no longer needs another voice: Piper's engine (GPL) and voices (non-commercial) are gone. It has to pass the voice's use restrictions on.
- **Not used because of its license:** XTTS-v2 (a more natural voice) is under the Coqui Public Model License, which allows non-commercial use only, covers its outputs, and has no commercial license on offer because the company has closed.

## Sources

- Supertonic 3: the `LICENSE` file of [supertone-oss-archive/supertonic-3](https://huggingface.co/supertone-oss-archive/supertonic-3) at revision aafc6e3; the example code: [supertone-oss-archive/supertonic](https://github.com/supertone-oss-archive/supertonic) (MIT).
- Piper engine: `pip` metadata of the installed `piper-tts 1.8.0` (`GPL-3.0-or-later`); [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl).
- Piper voices: `MODEL_CARD` files in [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) for [tr_TR-dfki-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/tr/tr_TR/dfki/medium/MODEL_CARD), [en_US-ryan-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/en/en_US/ryan/medium/MODEL_CARD) and [en_US-libritts_r-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/en/en_US/libritts_r/medium/MODEL_CARD); the catalogue listing of Turkish voices via the Hugging Face API.
- openWakeWord: [README](https://github.com/dscripka/openWakeWord).
- Whisper conversion: [model card](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo). `bge-m3`: [model card](https://huggingface.co/BAAI/bge-m3).
- `qwen3.5`, `gemma4` and `embeddinggemma`: the license text Ollama ships with each model (`ollama show <model> --license`); [Gemma Terms of Use](https://ai.google.dev/gemma/terms).
- XTTS-v2: [Coqui Public Model License](https://coqui.ai/cpml), as summarised by secondary sources.
- Python packages: `pip-licenses` run on the development environment; on 2026-12-18, the metadata of every package `requirements.txt` installs, walked from the file through each package's requirements.
- PyAV and FFmpeg: `av._core.library_meta` (the build's configuration and licence) and the files in `av.libs`; [pyav-ffmpeg](https://github.com/pyav-org/pyav-ffmpeg).
- torch: the files in `torch/lib` and `torch-*.dist-info/licenses` of `2.14.0+cu126`; [NVIDIA CUDA EULA](https://docs.nvidia.com/cuda/eula).
