"""
What to install on this machine, and how much it downloads. No side effects: the machine is
described by a `Machine`, so every decision here is tested without a GPU or a network.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.profiles import BATTERY
from core.vram import DEFAULT_RESERVED_GIB, TYPING_LADDER, available_model, choose

# The PyTorch wheels Halcyon was developed against. The CUDA ones carry their own CUDA runtime,
# so only a recent enough NVIDIA driver is needed; the default PyPI wheel on Windows is CPU-only.
TORCH_CUDA_INDEX = "https://download.pytorch.org/whl/cu126"
TORCH_CPU_INDEX = "https://download.pytorch.org/whl/cpu"
# CUDA 12.x needs at least this driver on Windows (NVIDIA's CUDA compatibility table).
MIN_DRIVER = (528, 33)

# Download sizes in GB (10^9 bytes, as disks and download pages count). Measured 1 December 2026
# (the packages on 7 December): the models from the Ollama registry's manifests, the speech models
# from the Hugging Face cache, the installers from their Content-Length. The packages are the 119
# files pip resolves for Python 3.12 (`pip install --dry-run --report`), each sized by its
# Content-Length; the CUDA set agrees with a real install, whose pip cache grew by 2.9 GB. Piper
# (0.034 GB) was one of them until 31 December 2026 and is taken off here.
LLM_DOWNLOAD_GB = {"qwen3.5:2b": 2.68, "qwen3.5:4b": 3.32, "qwen3.5:9b": 6.55,
                   "mimo-v2.6:9b": 6.55, "qwen3.5:27b": 17.48}
WHISPER_DOWNLOAD_GB = {"base": 0.15, "small": 0.49, "large-v3-turbo": 1.62}
VOICES_DOWNLOAD_GB = 0.40            # Supertonic 3, which speaks both languages
PACKAGES_CUDA_GB = 2.81              # torch 2.14.1+cu126 (2.60) and the rest of requirements.txt
PACKAGES_CPU_GB = 0.33               # torch 2.15.0+cpu (0.13) and the same rest
OLLAMA_SETUP_GB = 1.95
# Installed size is larger than the download: wheels are compressed. The CUDA wheels unpack to
# 4.81 GB and the real environment was 5.12 GB (pip itself, compiled files); the processor
# wheels unpack to 1.10 GB, so about 1.4 GB with the same overhead.
PACKAGES_CUDA_DISK_GB = 5.2
PACKAGES_CPU_DISK_GB = 1.5
OLLAMA_DISK_GB = 4.5


@dataclass(frozen=True)
class Gpu:
    name: str
    total_gib: float
    free_gib: float                   # what the planner may use: free plus what an idle Ollama holds
    driver: tuple[int, ...] = (0,)

    @property
    def driver_ok(self) -> bool:
        return self.driver >= MIN_DRIVER


@dataclass(frozen=True)
class Machine:
    gpu: Gpu | None
    ollama: bool                      # the ollama command is installed
    winget: bool
    free_disk_gb: float
    pulled: frozenset[str] = frozenset()   # models Ollama already has
    cached: frozenset[str] = frozenset()   # speech downloads already here: "whisper-small", "voices"
    packages: bool = False                  # an environment from an earlier run is there to reuse
    webview2: bool = True                   # the Edge WebView2 Runtime the window draws with


@dataclass(frozen=True)
class Download:
    what: str
    gb: float


@dataclass(frozen=True)
class InstallPlan:
    cuda: bool
    llm_model: str
    stt_model: str
    whisper: tuple[str, ...]          # the Whisper models to fetch
    profile: str                      # the name the window will report, e.g. gpu-9b-8k
    downloads: tuple[Download, ...]
    disk_gb: float                    # what it needs on disk, the downloads unpacked
    notes: tuple[str, ...] = ()

    @property
    def download_gb(self) -> float:
        return round(sum(d.gb for d in self.downloads), 2)

    @property
    def torch_index(self) -> str:
        return TORCH_CUDA_INDEX if self.cuda else TORCH_CPU_INDEX


def make_plan(machine: Machine) -> InstallPlan:
    """
    The setup the window would choose on this machine (core/profiles.resolve, typing first), and
    everything it has to download for it. The planner is asked for the best model that fits, not
    the best one installed: nothing is installed yet.
    """
    notes: list[str] = []
    gpu = machine.gpu
    # Free memory during setup depends on what is open at that moment; the window plans again at
    # every start. So plan for the card with the usual desktop open, or what is free now if more.
    usable = max(gpu.free_gib, gpu.total_gib - DEFAULT_RESERVED_GIB) if gpu else 0.0
    plan = choose(usable, None, TYPING_LADDER)[0] if gpu else None
    if plan is not None and not gpu.driver_ok:
        # CUDA 12 cannot start on it: a CUDA PyTorch and a GPU model would be downloaded for nothing
        # and the last check would fail (review). The processor plan, as the note says.
        notes.append("driver")
        plan = None
    if plan is not None:
        # A repair or an update keeps the 9B model that is there (core/vram.py, PREDECESSOR).
        llm = available_model(plan.llm_model, machine.pulled) or plan.llm_model
        stt, profile = plan.stt_model, plan.name
    else:
        llm, stt, profile = BATTERY.llm_model, BATTERY.stt_model, BATTERY.name
        if gpu is not None and not notes:
            notes.append("gpu_too_small")
    cuda = plan is not None
    # On the GPU the window starts with the small Whisper when memory is short and the microphone
    # takes the large one whenever it fits (core.vram.speech_model_now). Which one a start picks
    # depends on what else is open then, so both are fetched (review: a busy desktop later meant
    # a 0.49 GB download at the first press of the microphone).
    whisper = tuple(dict.fromkeys((stt, "large-v3-turbo", "small") if cuda else (stt,)))

    downloads = [Download("packages", PACKAGES_CUDA_GB if cuda else PACKAGES_CPU_GB)]
    disk = PACKAGES_CUDA_DISK_GB if cuda else PACKAGES_CPU_DISK_GB
    if machine.packages:
        disk = 0.0          # a repair reuses what is installed; not charged again (review)
    if not machine.ollama:
        downloads.append(Download("ollama", OLLAMA_SETUP_GB))
        disk += OLLAMA_DISK_GB
    if llm not in machine.pulled:
        downloads.append(Download(llm, LLM_DOWNLOAD_GB[llm]))
        disk += LLM_DOWNLOAD_GB[llm]
    speech = [Download(f"whisper-{name}", WHISPER_DOWNLOAD_GB[name]) for name in whisper]
    for item in [*speech, Download("voices", VOICES_DOWNLOAD_GB)]:
        if item.what not in machine.cached:
            downloads.append(item)
            disk += item.gb
    if not machine.ollama and not machine.winget:
        notes.append("no_winget")
    if not machine.webview2:
        notes.append("webview2")
    if machine.free_disk_gb < disk:
        notes.append("disk")
    return InstallPlan(cuda, llm, stt, whisper, profile, tuple(downloads), round(disk, 1), tuple(notes))
