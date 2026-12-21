# Licenses of what Halcyon uses

Halcyon's own code is [MIT](../LICENSE). It is a personal, non-commercial project, and everything it uses is free for that. Some of the parts it depends on carry stricter terms, which would matter to anyone who wanted to use Halcyon commercially or ship it as a bundled installer. They are listed here with the evidence, so nobody has to find out the hard way.

Checked on 2026-10-11 against each component's own license file, package metadata or model card (sources at the end). This is not legal advice.

**The repository contains no third-party model weights or voices.** Models are downloaded by the user from their original sources and are git-ignored, so Halcyon redistributes none of them.

## Code

All direct dependencies in `requirements.txt` are MIT, BSD or Apache-2.0 except two:

| Package | License | What it means |
|---|---|---|
| `piper-tts` (speech synthesis engine) | **GPL-3.0-or-later** | Fine to install and use. A *distributed bundle* that includes it (for example the packaged installer on the roadmap) would have to be offered under GPL-compatible terms, or fetch Piper at install time instead of including it. The older `rhasspy/piper` was MIT, but is archived. |
| `py7zr` (archive extraction) | LGPL-2.1-or-later | Used as a normal library; no obligation beyond keeping it replaceable. |

## Models and voices

| Component | License | Used for | Note |
|---|---|---|---|
| Whisper `large-v3-turbo` (faster-whisper conversion) | MIT | Speech recognition | |
| Silero VAD | MIT | Detecting speech | |
| `qwen3.5` (2B / 4B / 9B, via Ollama) | Apache-2.0 | The language model | |
| `gemma4:26b-a4b`, `gemma4:e4b` (via Ollama) | Apache-2.0 | Deep mode ([MODES.md](MODES.md)) | Checked 2026-11-25 from the license text Ollama ships with each model. The earlier Gemma models were under the custom Gemma Terms; these two are not. |
| `embeddinggemma` | Gemma Terms of Use | Planned memory search | Permits commercial use, but with use restrictions and terms that must be passed on if the model is redistributed. Not an open-source license. |
| `bge-m3` | MIT | Planned memory search (alternative) | See [MEMORY.md](MEMORY.md) |
| Piper voice `tr_TR-dfki-medium` | **CC BY-NC-SA 4.0** | Turkish voice | Non-commercial; adaptations must be shared alike. |
| Piper voice `en_US-ryan-medium` | **CC BY-NC-SA 4.0** | English voice | Non-commercial; adaptations must be shared alike. |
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
| The other 120 packages `requirements.txt` pulls in | PyPI | MIT, BSD, Apache-2.0, ISC or PSF, except the rows below | Read from each installed package's metadata (all of them, not only the direct ones). |
| `piper-tts` | PyPI | **GPL-3.0-or-later** | As above (Code). |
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
| Piper voices (Turkish, English) | Hugging Face | **CC BY-NC-SA 4.0** | Non-commercial. To be replaced. |

**So, before anything is sold:** the voices and Piper's engine (known), and two open questions above: `clr-loader` and `rarfile`. PyAV, with its x264 and x265, is no longer installed. The 2B, 4B and 27B models need `ollama show --license` once they are here. NVIDIA's terms come with the PyTorch download; a product that installs it for the customer should say so.

## What this means in practice

- **Using Halcyon yourself, or as a portfolio project: no problem.** Everything above allows it.
- **A commercial product would need these replaced or relicensed:**
  - *Voices.* Piper's catalogue has exactly one Turkish voice, and it is non-commercial, so there is currently no permissively licensed Turkish voice in Piper. For English, `en_US-libritts_r-medium` lists CC BY 4.0 (whether the voice it was fine-tuned from adds terms was not checked). Another engine would be needed for Turkish: Chatterbox Multilingual (MIT, lists Turkish) is the candidate to evaluate, but it is much heavier than Piper.
  - *Piper's engine,* because of the GPL, or a decision to keep Halcyon's distributed form GPL-compatible.
- **Not used because of its license:** XTTS-v2 (a more natural voice) is under the Coqui Public Model License, which allows non-commercial use only, covers its outputs, and has no commercial license on offer because the company has closed.

## Sources

- Piper engine: `pip` metadata of the installed `piper-tts 1.8.0` (`GPL-3.0-or-later`); [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl).
- Piper voices: `MODEL_CARD` files in [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) for [tr_TR-dfki-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/tr/tr_TR/dfki/medium/MODEL_CARD), [en_US-ryan-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/en/en_US/ryan/medium/MODEL_CARD) and [en_US-libritts_r-medium](https://huggingface.co/rhasspy/piper-voices/raw/main/en/en_US/libritts_r/medium/MODEL_CARD); the catalogue listing of Turkish voices via the Hugging Face API.
- openWakeWord: [README](https://github.com/dscripka/openWakeWord).
- Whisper conversion: [model card](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo). `bge-m3`: [model card](https://huggingface.co/BAAI/bge-m3).
- `qwen3.5`, `gemma4` and `embeddinggemma`: the license text Ollama ships with each model (`ollama show <model> --license`); [Gemma Terms of Use](https://ai.google.dev/gemma/terms).
- XTTS-v2: [Coqui Public Model License](https://coqui.ai/cpml), as summarised by secondary sources.
- Python packages: `pip-licenses` run on the development environment; on 2026-12-18, the metadata of every package `requirements.txt` installs, walked from the file through each package's requirements.
- PyAV and FFmpeg: `av._core.library_meta` (the build's configuration and licence) and the files in `av.libs`; [pyav-ffmpeg](https://github.com/pyav-org/pyav-ffmpeg).
- torch: the files in `torch/lib` and `torch-*.dist-info/licenses` of `2.14.0+cu126`; [NVIDIA CUDA EULA](https://docs.nvidia.com/cuda/eula).
