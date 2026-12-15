"""Reading the machine for the plan: the NVIDIA card, Ollama, winget and the disk. Standard library only."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

from core.ollama_server import find_ollama
from installer.plan import Gpu, Machine

OLLAMA_HOST = "127.0.0.1:11434"      # the window's server (config.OLLAMA_BASE_URL); setup pins it
OLLAMA_URL = f"http://{OLLAMA_HOST}"


def parse_nvidia_smi(output: str) -> tuple[str, float, float, tuple[int, ...]] | None:
    """(name, total GiB, free GiB, driver) from `nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version`."""
    line = output.strip().splitlines()[0] if output.strip() else ""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 4:
        return None
    try:
        total, free = float(parts[1]) / 1024, float(parts[2]) / 1024
        driver = tuple(int(x) for x in parts[3].split("."))
    except ValueError:
        return None
    return parts[0], total, free, driver


def read_gpu(run=subprocess.run) -> Gpu | None:
    try:
        result = run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version",
                      "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    parsed = parse_nvidia_smi(result.stdout or "") if result.returncode == 0 else None
    if parsed is None:
        return None
    name, total, free, driver = parsed
    from core.vram import ollama_reclaimable_gib

    # An idle Ollama model's memory, its runner's included, comes back when the window starts.
    return Gpu(name, total, min(total, free + ollama_reclaimable_gib(OLLAMA_URL)), driver)


def ollama_models(timeout: float = 3.0) -> frozenset[str] | None:
    """The models Ollama has pulled, or None when its server does not answer."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError):
        return None
    names = set()
    for model in payload.get("models") or []:
        name = model.get("name") or model.get("model") or ""
        names.add(name)
        if name.endswith(":latest"):
            names.add(name[: -len(":latest")])
    return frozenset(names)


def pulled_on_disk(env=os.environ) -> frozenset[str]:
    """
    The models Ollama keeps, read from its folder. The window ends the Ollama it started, so when
    setup runs again its server is usually not there to ask, and the plan counted 6.55 GB again.
    """
    home = Path(env["OLLAMA_MODELS"]) if env.get("OLLAMA_MODELS") else Path.home() / ".ollama" / "models"
    library = home / "manifests" / "registry.ollama.ai" / "library"
    return frozenset(f"{path.parent.name}:{path.name}" for path in library.glob("*/*") if path.is_file())


# faster-whisper's names for the models in the planner (faster_whisper.utils._MODELS).
WHISPER_REPOS = {
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def hub_cache(env=os.environ) -> Path:
    """Where huggingface_hub keeps models: HF_HUB_CACHE, else HF_HOME/hub, else ~/.cache/huggingface/hub."""
    if env.get("HF_HUB_CACHE"):
        return Path(env["HF_HUB_CACHE"])
    home = Path(env["HF_HOME"]) if env.get("HF_HOME") else Path.home() / ".cache" / "huggingface"
    return home / "hub"


def cached_speech(root: Path, env=os.environ) -> frozenset[str]:
    """
    The speech downloads already on this computer. Only a hint for the sizes shown: the speech step
    checks again with faster-whisper itself before it skips anything.
    """
    found = set()
    for name, repo in WHISPER_REPOS.items():
        snapshots = hub_cache(env) / ("models--" + repo.replace("/", "--")) / "snapshots"
        if any(snapshots.glob("*/model.bin")):
            found.add(f"whisper-{name}")
    from voice.settings import TTSSettings

    voices = root / "models" / "piper"
    if all((voices / v / f"{v}.onnx").is_file() and (voices / v / f"{v}.onnx.json").is_file()
           for v in TTSSettings().voices.values()):
        found.add("voices")
    return frozenset(found)


# The Edge WebView2 Runtime's client id; where it is registered for all users or this user
# (Microsoft's "Detect if a WebView2 Runtime is already installed").
WEBVIEW2_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_KEYS = (
    ("HKEY_LOCAL_MACHINE", "SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_ID),
    ("HKEY_LOCAL_MACHINE", "SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_ID),
    ("HKEY_CURRENT_USER", "Software\\Microsoft\\EdgeUpdate\\Clients\\" + WEBVIEW2_ID),
)


def webview2_version(read=None) -> str | None:
    """
    The installed Edge WebView2 Runtime's version, or None. The window draws its page with it;
    without it pywebview falls back to a renderer that cannot run the page (review). Elsewhere than
    Windows there is nothing to look for: "".
    """
    if os.name != "nt" and read is None:
        return ""
    if read is None:
        import winreg

        def read(hive, key):
            with winreg.OpenKey(getattr(winreg, hive), key) as handle:
                return winreg.QueryValueEx(handle, "pv")[0]
    for hive, key in WEBVIEW2_KEYS:
        try:
            version = read(hive, key)
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return version
    return None


def read_machine(root: Path) -> Machine:
    return Machine(
        gpu=read_gpu(),
        ollama=find_ollama() is not None,
        winget=shutil.which("winget") is not None,
        free_disk_gb=shutil.disk_usage(root).free / 1e9,
        pulled=ollama_models() or pulled_on_disk(),
        cached=cached_speech(root),
        packages=(root / "venv" / "pyvenv.cfg").is_file(),
        webview2=webview2_version() is not None,
    )
