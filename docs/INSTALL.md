# Installing Halcyon

Download **`HalcyonSetup.exe`** from [Releases](https://github.com/SuleymanKilincc/Halcyon/releases) and double-click it, or clone the repository and double-click **`install.bat`** in it. Either way setup is the same. It needs Windows 10 or 11 and an internet connection; an NVIDIA graphics card is used when there is one. Nothing needs administrator rights.

## HalcyonSetup.exe

One file, 0.4 MB. It holds Halcyon's own files and nothing else: the Python packages and the models are downloaded by setup, after you agree to the plan.

- **One window, no console.** The first page shows the folder (`%LOCALAPPDATA%\Programs\Halcyon`, or one you pick). The second shows the plan for this computer: the model, each download with its size, and the disk space. Nothing is downloaded before you press *Download, install*. Then it shows the ten steps of `install.bat` with the size, the speed and the time left, and at the end offers to open Halcyon.
- **Stopping is safe.** Given up at the plan, a first installation leaves nothing behind. Stopped later, what was downloaded is kept, and running it again goes on from there.
- **Run again, it updates or repairs.** Its own files are replaced, files a newer version no longer has are removed, and everything else in the folder stays. The new files are unpacked completely first, so a full disk leaves the old version as it was.
- **Settings > Apps > Halcyon > Uninstall** removes the files, the Python environment, the voices and the shortcuts. Your chats, the Ollama and Whisper models, and any file you put in the folder are kept, and it says where they are. A copy of the uninstaller (0.4 MB) stays in the temporary folder, because a running program cannot delete itself.
- **It refuses** a folder that has something else in it, and to update or remove a Halcyon that is open.

It needs no administrator rights. `--dir FOLDER` puts it somewhere else. `--passive` shows the window but asks nothing, `--quiet` shows nothing; both agree to the plan and to the licences of what is installed with winget. `--files-only` stops after the files.

### Windows says the publisher is unknown

The file is not signed: a certificate costs money every year. Windows SmartScreen therefore shows "Windows protected your PC" for a new download; *More info* > *Run anyway* opens it. Do that only for a file from this project's Releases page. To check it, compare the output of this with `HalcyonSetup.exe.sha256` on the same page:

```powershell
Get-FileHash HalcyonSetup.exe
```

Or read it and build it yourself: `python -m scripts.build_setup` makes it from this repository with the C# compiler that is part of Windows (`packaging/Setup.cs`), and downloads nothing.

## What setup does

In order:

1. **Finds Python 3.12, 3.11 or 3.10.** If there is none, it offers to install Python 3.12 with winget (27 MB, for this user only).
2. **Reads the machine** and shows the plan before downloading anything: the graphics card, the setup the window will choose, each download with its size, the total, and the disk space it needs. Nothing happens until you say yes.
3. **Creates a Python environment** in the `venv` folder, so nothing is installed into the system's Python.
4. **Updates pip** in it when it is older than 25.
5. **Installs PyTorch** with CUDA 12.6 for an NVIDIA card, or the small processor-only build otherwise.
6. **Installs the other packages** from `requirements.txt`.
7. **Prepares Ollama**, the program that runs the language models. If it is missing, it asks before installing it with winget (1.95 GB), then starts it if it is not running.
8. **Downloads the language model** the plan chose (`ollama pull`, which shows its own progress).
9. **Makes a text-only copy of the model** (`mimo-v2.6:9b-text`) when it comes with a vision projector, which Halcyon does not use. It is made from the same files: nothing is downloaded and it takes almost no disk. The window uses the copy when it exists.
10. **Downloads the speech models**: Whisper for recognition and Supertonic 3, the voice that speaks Turkish and English, so the first press of the microphone does not wait for them.
11. **Creates "Halcyon" shortcuts** in the Start menu and on the desktop. They open the window with no console.
12. **Checks the result** with `python -m installer.check`: it shows the setup the window will choose (its own planner, typing first) and stops with an error if PyTorch cannot use the NVIDIA card it was installed for, or if Ollama does not have the model. Then it offers to open Halcyon.

Every command and its exit code goes to `install.log` in the Halcyon folder, and so does every line of the last check, which says what is missing. With `install.bat` the output of pip and Ollama stays on the screen only, because through a pipe they stop drawing their progress bars. The window reads their sizes another way (`installer/events.py`: pip's raw progress, Ollama's own API, the growing files of the speech models), so there the log has their output too. If a step fails, setup stops, says so and points to the log. Running `install.bat` again skips the steps that are done, so it is also how you repair or update an installation.

```
install.bat --plan        show what would be installed, change nothing
install.bat --yes         answer yes to every question
install.bat --lang en     messages in English (the default follows Windows' first language)
install.bat --uninstall   remove the Python environment and the shortcuts
```

`--plan` changes nothing: on a computer without Python it says so and stops, instead of offering to install Python. `--plan` and `--uninstall` cannot be given together.

Uninstalling removes only the shortcuts that open this copy's environment, and says so if a file could not be removed (a Halcyon still open holds its environment). It keeps your chats (`%LOCALAPPDATA%\Halcyon`) and the Ollama models, and says how to remove a model.

## What it downloads

Sizes in GB (10⁹ bytes), measured 1 December 2026, the Python packages on 7 December. The packages are the 119 files pip resolves for Python 3.12 (`pip install --dry-run --report`), each sized by the server; the CUDA set agrees with a real install, whose pip cache grew by 2.9 GB. PyTorch is most of it: 2.60 GB for CUDA, 0.13 GB for the processor. Piper (0.03 GB) was among them until 31 December 2026; the sizes below are without it.

| Item | When | Download |
|---|---|---|
| Python packages, with PyTorch for CUDA 12.6 | NVIDIA card | 2.81 |
| Python packages, with PyTorch for the processor | no NVIDIA card | 0.33 |
| Ollama | not installed yet | 1.95 |
| mimo-v2.6:9b, qwen3.5:4b / 2b / 27b | the one the plan chose | 6.55 / 3.32 / 2.68 / 17.48 |
| Whisper large-v3-turbo / small / base | NVIDIA: large-v3-turbo and small; processor: base | 1.62 / 0.49 / 0.15 |
| Supertonic 3, the voice, Turkish and English | always | 0.40 |

What is already on the computer (an Ollama model, a Whisper model in the Hugging Face cache, the voices) is left out of the total.

## Decisions, and what they rest on

**Which model.** Setup asks the window's own planner (`core/vram.py`, typing first) which setup fits, so it downloads the model the window will use. The free graphics memory during setup depends on what happens to be open at that moment. A browser left open made it 6.4-6.5 GB instead of the usual 7.07 on the development card, and the plan dropped to the small Whisper. Setup now plans for the card with the usual desktop open (its total minus 0.9 GB, measured 0.83-0.92) or for what is free right now, whichever is more. The window plans again at every start in any case.

**Both Whisper models on a GPU.** The window starts with the small Whisper when memory is short. Then the microphone takes the large one whenever it fits at that moment (docs/UI.md). Which one a start picks depends on what else is open then, so setup fetches both, rather than leaving a 1.6 GB or 0.49 GB download for the first time you press the microphone.

**Set up before 21 December 2026.** The 9B model was `qwen3.5:9b` then. Halcyon goes on using it, and running setup again downloads no other. To change to the new one: `ollama pull mimo-v2.6:9b` (6.6 GB), then run setup once more, which makes its text-only copy. Afterwards `ollama rm qwen3.5:9b-text qwen3.5:9b` frees the old one's space.

**A text-only copy of the model.** On 10 December 2026 `qwen3.5:9b` came from the Ollama registry with a vision projector (0.92 GB). Ollama 0.40.18 loaded it with every request and set 1152 MiB aside for it, so on the 8 GB card one of the 33 layers went to the processor: 88% of the model on the GPU at 8k context, 36 tokens per second. That was on an otherwise idle card, where the documented run had been 100% and about 41. A copy made from the same weights without the projector put 33 of 33 layers on the GPU, used 0.84 GiB less, wrote 41 tokens per second, gave the same answer to the same prompt and still called tools. Halcyon reads and writes only text. So setup makes the copy (`core/textonly.py` drops the `FROM` line whose file is a `clip` projector), and the window sends the copy's name to Ollama when it exists, keeping the model's own name for the planner's measured tables.

**pip updated first.** A new environment gets the pip its Python came with. On 7 December 2026 Python 3.10's pip 23.0.1 refused a wheel on PyTorch's index (it read the name `typing_extensions` as inconsistent with `typing-extensions`), tried to build that package from source and failed, so PyTorch never installed. Python 3.12's pip 25.0.1 had worked, and pip 26.3 resolved the same request on 3.10. It is a step of its own, so an older environment is repaired in place instead of being rebuilt.

**PyTorch only from PyTorch's index.** On 1 December 2026, with the CUDA index given to pip as an *extra* index, Python 3.11 and 3.12 resolved to PyPI's `torch 2.15.0`, which on Windows is processor-only, over `2.14.1+cu126`. pip takes the highest version from any index. So torch is installed alone from its own index. Then the version that landed is pinned with a constraints file while the rest of `requirements.txt` is installed, so no other package can swap it back.

**Python 3.10 to 3.12.** `requirements.txt` resolves on all three (checked with `uv pip compile` for Windows, wheels required for every compiled package). It does not resolve on 3.13: `numpy<2` has no wheels there, and `langchain-community` 0.4 needs numpy 2. Python 3.10 reached its end of life in October 2026, so setup prefers 3.12 and installs 3.12 when there is none.

**A small .exe around the script, not a bundle.** A PyInstaller bundle with torch is reported at 3-4 GB (docs/PRODUCT.md), and it would still have to download the models. `HalcyonSetup.exe` carries only Halcyon's own files and runs the same steps (`python -m installer --events`) in its own window, so there is one setup to test, and it can be repaired by running it again. It is written in C# for the .NET Framework because both the compiler and the runtime are part of Windows 10 and 11: building it needs no download, and running it needs nothing installed.

**Turkish letters in the user's name.** Halcyon is installed under the user's folder, so "C:\Users\Süleyman" is part of every path. On 15 December 2026, from such a folder, espeak-ng (inside Piper) did not find its data and ended the whole program, and torch could not open Silero's voice detector. `voice/paths.py` gives espeak the folder's 8.3 name, or a copy under ProgramData where the disk keeps none, and the detector is read in Python (since 31 December 2026 without torch, [VOICE.md](VOICE.md#endpointing)). The shortcuts had the same trouble one step further: `WScript.Shell` writes paths in the system's code page, so on a Windows set to English the link of a user called Işıl opened nothing. They are now filled in through `Shell.Application`, which keeps every letter. Afterwards both voices and the detector loaded, and Turkish was spoken, from a folder named "Süleyman Kılınç ğşç". Whisper (the tiny model, on the processor) and ONNX Runtime had opened their files there without help.

**A release is a tag.** Pushing a tag such as `v0.3.0` builds the file on GitHub's Windows machine and puts it on a draft release with its SHA-256 (`.github/workflows/release.yml`). The build stops if the tag is not the version in `ui/app.py`. Publishing the draft is done by hand.

## Checked

**Tests.** `tests/test_installer.py`, 40 tests, and `tests/test_textonly.py`, 10, no GPU, network or Ollama needed:

- the plan for the development card, for a busy desktop, for a 4 GB card, for no NVIDIA card, for a card too small for any model, for a driver too old for CUDA 12 (the processor plan, so no CUDA download is wasted);
- a repair run does not count the installed packages against the disk again; a Piper voice without its config is not taken as downloaded;
- a PyTorch older than `requirements.txt` asks for is not taken as installed;
- what is already downloaded is not counted again; low disk space and a missing winget are found before anything is downloaded;
- every model the planner can choose has a download size;
- `nvidia-smi` output, and the Hugging Face cache, are read correctly;
- the steps run in order; a second run skips what is done; a failed step stops setup and names the log;
- an old pip is updated before torch, without rebuilding the environment;
- torch comes only from PyTorch's index and is pinned; a processor torch left from an earlier run is replaced;
- Ollama is installed only after asking, and a server that never answers stops setup;
- the last check asks for the model and the card the plan chose; it fails when PyTorch cannot use the card or Ollama lacks the model, and only warns when the card is busy at that moment;
- the text-only copy drops exactly the projector's line, read from the file's own metadata key by key; only Ollama's own blob files are opened; a model with no projector gets no copy, a copy made from the model's current files is not made again, and one left from older weights is; a model that cannot be inspected is named in a warning and setup goes on;
- the window sends the copy's name for its requests and its unload, keeps the plan's name for everything else, and counts a loaded copy like its model; it asks Ollama for its models once at start, never during a reply, falls back to the model itself if the copy disappears while it is open, and a manual `--model` is sent by its exact name;
- uninstalling asks first, with "no" as the default, removes only this copy's shortcuts, and says what it could not remove;
- `--plan` and `--uninstall` exclude each other, and setup uses the same Ollama server as the window;
- a missing Edge WebView2 Runtime, which draws the window, is named in the plan and fails the last check;
- `install.bat` looks for exactly the Python versions setup accepts; every message exists in both languages with the same blanks;
- the shortcut and the window use the same icon file and the same taskbar id, so a pinned shortcut is the window's own icon;
- the last check's lines reach the log as well as the screen.

`tests/test_installer_events.py`, 13 tests, covers what the window is told: pip's and Ollama's progress, failed steps, an update's plan, and models found while Ollama is closed. `tests/test_setup_exe.py`, 17 tests, builds `HalcyonSetup.exe` and runs it on Windows, always in a folder of the test's own with a Turkish name: a first install, one cut short, an update that keeps the user's files, an open Halcyon, a folder that is not Halcyon's, a file list that points outside the folder, an uninstall with a path longer than 260 characters or a link to another folder, and shortcuts for a user name with letters from three alphabets. `tests/test_paths.py`, 7 tests, covers the Turkish user name, with the real Piper where it is installed.

Thirty-three deliberate breaks of the code (each decision above undone in turn, the pip step, the last check, the fixes from review and the text-only copy among them) each turned a test red.

**Real installations**, each on a clean copy of the repository on the development laptop (RTX 4060 Laptop, 8 GB):

- *1 December 2026, Python 3.12.* Every step ran, exit 0, in 23 minutes (1373 s). The environment came to 5.12 GB. The shortcuts were made and the window opened, but it showed the demo's sample chats: the page had started the demo when the bridge to Python was not there within 300 ms. That could not be made to happen again (the bridge came within 20-160 ms on Python 3.10 and 3.12, also with nothing compiled yet), but the timer is gone: in the window the page now waits for the bridge, and says so if it never comes.
- *7 and 10 December 2026, Python 3.10.* PyTorch failed to install: Python 3.10's own pip could not read PyTorch's index (see *pip updated first*). With the pip step added and the same old-pip environment put back, setup updated pip and installed PyTorch and the packages. It was stopped halfway through downloading `qwen3.5:9b` (2.4 of 5.6 GB). Run again three days later, it skipped the environment, pip and PyTorch as done, went on with the download where it had stopped, then fetched the speech models, made the shortcuts and passed the check (`gpu-9b-8k`, CUDA available): exit 0. The model download took 42 minutes at about 3 MB/s, most of the time. The window opened from that environment reached Python, said *Ready* and loaded `qwen3.5:9b`, with 12% of it on the processor (see *A text-only copy of the model*). With the copy step added, setup ran again in 26 seconds: it skipped every download, made `qwen3.5:9b-text`, and the check named it as what goes to Ollama. The window it opened loaded the copy with 33 of 33 layers on the GPU.

- *15 December 2026, the window of `HalcyonSetup.exe`.* On the development laptop, from a folder with Turkish letters and with downloads turned off (the packages and models were already there): all ten steps, the shortcut and the Settings entry, exit 0 in 52 seconds. Pressed through by its own buttons, it changed language, showed the plan, and left nothing behind when given up there. Stopped in the middle of a download (from a stand-in for Ollama that sends slowly), it ended that download, and its own uninstaller then removed everything.
- *21 December 2026, the window's new look.* It has the two glass themes of the Halcyon window (docs/UI.md) and takes the one Windows is set to. `HALCYON_SETUP_THEME=light` or `dark` overrides that, for pictures. The welcome, Python, plan, installation, details and failure pages were drawn in both themes with made-up data; no real installation was run with the new look.
- *15 December 2026, a Windows that never had Ollama or the models* (GitHub's runner, no graphics card, `.github/workflows/install.yml`). The window installed Ollama, the processor's PyTorch, `qwen3.5:2b` and the voices and passed its check in 4 minutes on that connection. A second run took 12 seconds. Then it was removed as Settings does, and nothing was left. Python was already there.

**Not yet:**

- The deep-mode model packs are not downloaded by setup; the window names the `ollama pull` command when a pack is missing.
- The window has not downloaded the NVIDIA packages and the 9B model on a computer that had neither; those downloads are the `install.bat` installations above. It has not installed Python itself on a computer without one.
- It is not signed, and Halcyon does not update itself: Settings in the window links to the new versions.
- Setup downloads only the model the plan chose. When something else holds graphics memory, the window cannot step down to a smaller model, because none is there, and part of the model runs on the processor. `ollama pull qwen3.5:4b` gives it one to step down to.
