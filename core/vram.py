"""
VRAM planning: pick the best models that fit the GPU actually present.

Halcyon loads two models onto the same card - Whisper for speech recognition and
an LLM through Ollama - and the right pair depends entirely on how much memory
is free. A fixed rule cannot serve a 4 GB RTX 3050 and a 32 GB RTX 5090 at the
same time: the first overflows (layers spill to the CPU and every token slows
down), the second sits mostly idle.

The planner works in two layers:

1. **Plan** - choose from a ladder of configurations, best first, the first one
   whose measured memory fits the free VRAM.
2. **Verify** - after the LLM is loaded, ask Ollama how much of it really landed
   on the GPU, and step down the ladder if any of it spilled. Ollama keeps more
   headroom than the sizes it reports (see HEADROOM_GIB), so the plan is a
   well-informed first guess and the verification is what makes it correct on
   hardware nobody has tested.

All sizes are GiB. Re-measure with `python -m bench.vram`.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from dataclasses import dataclass, replace

from core.textonly import base_name

# --------------------------------------------------------------- measurements
# Measured on an RTX 4060 Laptop GPU (8 GB) with bench/vram.py.

# faster-whisper, int8_float16, after one inference (buffers allocated).
WHISPER_GIB = {
    "base": 0.19,
    "small": 0.29,
    "large-v3-turbo": 1.01,
}

# Total memory Ollama reports for the model at each context length.
LLM_GIB: dict[str, dict[int, float]] = {
    "qwen3.5:2b": {4096: 2.19, 8192: 2.30, 16384: 2.41, 32768: 2.55},
    "qwen3.5:4b": {4096: 2.91, 8192: 3.04, 16384: 3.38, 32768: 3.82},
    # The text-only copy the installer makes (core/textonly.py), measured again on 19 December
    # 2026 with Ollama 0.40.24, which turns flash attention on by itself. The first figures
    # (5.11 / 5.24 / 6.10 / 6.74, Ollama of September with the vision projector loaded) made a
    # 16k context spill; this copy runs 32k wholly on the GPU. The full model with its
    # projector now needs 5.96 GiB at 8k and spills even there: the step after loading
    # (core/fit.py) catches that where the copy could not be made.
    "qwen3.5:9b": {4096: 4.97, 8192: 5.10, 16384: 5.36, 32768: 5.87},
    # The same architecture and size as the model above, measured on 21 December 2026 with the
    # text-only copy: the same figures at every length.
    "mimo-v2.6:9b": {4096: 4.97, 8192: 5.10, 16384: 5.36, 32768: 5.87},
    # NOT measured - the 27B model (17.5 GB download) has not been pulled on
    # the development machine. Scaled from the 9B figures: weights by download
    # size (17.48 / 6.55 GB), context cost doubled. Treat as an estimate; the
    # verification step corrects it on real hardware.
    "qwen3.5:27b": {4096: 13.64, 8192: 13.90, 16384: 15.62, 32768: 16.90},
}
ESTIMATED = {"qwen3.5:27b"}

# The model a rung ran on before, which needs the same memory. A machine set up with it goes on
# using it: a new default must not leave a working installation without a model, nor download
# several gigabytes nobody asked for.
PREDECESSOR = {"mimo-v2.6:9b": "qwen3.5:9b"}

# Free VRAM that must remain after both models are counted. Ollama decides
# placement with a larger internal estimate than the size it reports, so a
# configuration can "fit" on paper and still spill. Calibrated against what
# was observed on the 8 GB card (7.07 GiB free with nothing loaded):
#   9b @ 8k with large-v3-turbo also loaded -> ran 100% on the GPU (must fit:
#       6.25 GiB, so the headroom can be at most 0.82)
#   9b @ 16k with nothing else loaded       -> spilled onto the CPU (must not
#       fit; with Whisper added it needs 7.11 GiB, rejected by any headroom)
# 0.5 satisfies both. It is a calibrated heuristic, not a law: how much Ollama
# reserves is not documented and was not fully predictable from outside, which
# is why the result is always verified after loading.
HEADROOM_GIB = 0.5

# What the desktop and other programs typically occupy when the free amount
# cannot be read directly (measured 0.83-0.92 GiB on the development machine).
DEFAULT_RESERVED_GIB = 0.9


@dataclass(frozen=True)
class Plan:
    llm_model: str
    num_ctx: int
    stt_model: str

    @property
    def name(self) -> str:
        # The speech model is part of the name whenever it is not the default
        # large one, so two plans that share a language model stay distinct.
        size = self.llm_model.split(":")[1]
        suffix = "" if self.stt_model == "large-v3-turbo" else f"-{self.stt_model}"
        return f"gpu-{size}-{self.num_ctx // 1024}k{suffix}"

    @property
    def needed_gib(self) -> float:
        return LLM_GIB[self.llm_model][self.num_ctx] + WHISPER_GIB[self.stt_model]

    @property
    def estimated(self) -> bool:
        return self.llm_model in ESTIMATED


# Best first. The order encodes priorities: a larger language model is worth
# more than a longer context (8k is ample for spoken turns), and the large
# Whisper is kept as long as possible because the smaller ones are poor at
# Turkish (on the same sentence, `base` heard "BİVİ SAYA RIM'ın" where
# large-v3-turbo heard "Bilgisayarımın").
LADDER: tuple[Plan, ...] = (
    Plan("qwen3.5:27b", 32768, "large-v3-turbo"),
    Plan("qwen3.5:27b", 16384, "large-v3-turbo"),
    Plan("qwen3.5:27b", 8192, "large-v3-turbo"),
    # MiMo rather than Qwen since 21 December 2026: docs/MODEL_SELECTION.md.
    Plan("mimo-v2.6:9b", 32768, "large-v3-turbo"),
    Plan("mimo-v2.6:9b", 16384, "large-v3-turbo"),
    Plan("mimo-v2.6:9b", 8192, "large-v3-turbo"),
    Plan("qwen3.5:4b", 8192, "large-v3-turbo"),
    Plan("qwen3.5:4b", 8192, "small"),
    Plan("qwen3.5:2b", 8192, "small"),
    Plan("qwen3.5:2b", 4096, "base"),
)

def _typing_first(ladder: tuple[Plan, ...]) -> tuple[Plan, ...]:
    """
    For each language model, its rungs as they are, then the same rungs with the small Whisper,
    then the next smaller model. The small Whisper is what keeps the larger model, not a way to
    a longer context: where the large Whisper fits beside a model, it is kept.
    """
    seen: dict[str, Plan] = {}
    models = list(dict.fromkeys(p.llm_model for p in ladder))
    for model in models:
        rungs = [p for p in ladder if p.llm_model == model]
        smaller = [Plan(p.llm_model, p.num_ctx, "small") for p in rungs if p.stt_model == "large-v3-turbo"]
        for plan in rungs + smaller:
            seen.setdefault(plan.name, plan)
    return tuple(seen.values())


# For the window, where most turns are typed and Whisper is loaded only when the microphone is
# pressed: a larger language model is worth more than the large Whisper, so each model is tried
# with the small one before a smaller model is (never for a longer context). Measured with bench/stt_eval.py on the development
# machine (docs/MODEL_SELECTION.md): with 6.7 GB free, the voice ladder gave the 4B model with
# the large Whisper (9B + large missed by 0.05 GB); this one gives the 9B model with the small
# Whisper, which is as accurate on clear Turkish speech (8% WER) and faster (0.20 s against
# 0.44 s per sentence), but worse from across a room (48% against 22%). The large Whisper on
# the CPU was no way out: 13.5 s per sentence.
TYPING_LADDER: tuple[Plan, ...] = _typing_first(LADDER)

PLANS_BY_NAME = {p.name: p for p in TYPING_LADDER}


def fits(plan: Plan, free_gib: float) -> bool:
    return plan.needed_gib + HEADROOM_GIB <= free_gib


def available_model(model: str, installed: set[str] | frozenset[str] | None) -> str | None:
    """`model` when it is installed (or nothing is known), else its predecessor when that is, else None."""
    if installed is None or model in installed:
        return model
    earlier = PREDECESSOR.get(model)
    return earlier if earlier in installed else None


def _available(plan: Plan, installed: set[str] | None) -> Plan | None:
    model = available_model(plan.llm_model, installed)
    return replace(plan, llm_model=model) if model else None


def choose(free_gib: float, installed: set[str] | None = None,
           ladder: tuple[Plan, ...] = LADDER) -> tuple[Plan | None, Plan | None]:
    """
    Return (plan to use, best plan the card could run).

    `installed` limits the choice to models already pulled into Ollama, so a
    large card never selects a model that is not there. The second value is
    the best plan ignoring what is installed; when it differs, the caller can
    suggest pulling a better model. Either is None when nothing fits.
    """
    best_possible = next((p for p in ladder if fits(p, free_gib)), None)
    if installed is None:
        return best_possible, best_possible
    usable = next((there for p in ladder if fits(p, free_gib) and (there := _available(p, installed))), None)
    return usable, best_possible


def step_down(current: Plan, installed: set[str] | None = None,
              ladder: tuple[Plan, ...] | None = None) -> Plan | None:
    """
    The next rung below `current` whose language model is installed.

    Used after a spill. The language model is loaded and checked before
    Whisper, so the speech model can still change at that point too.
    """
    if ladder is None:
        ladder = LADDER if current.name in {p.name for p in LADDER} else TYPING_LADDER
    # The window loads no Whisper at start, so only the language model can have spilled: a
    # step must make it smaller. Stepping from 9b-8k to 9b-8k-small reloaded the same model to
    # spill again (found in review). The voice ladder keeps its rule, where a smaller Whisper
    # is a step too.
    typing = ladder is TYPING_LADDER

    def size(plan: Plan) -> float:
        return LLM_GIB[plan.llm_model][plan.num_ctx] if typing else plan.needed_gib

    # By name: a rung running on its model's predecessor is not in the ladder itself.
    at = [p.name for p in ladder].index(current.name)
    for plan in ladder[at + 1:]:
        # Down means less memory: in the typing ladder the small-Whisper rungs of a model come
        # after its 8k rung but can need more (a 32k context), which would spill again.
        there = _available(plan, installed)
        if there and size(there) < size(current):
            return there
    return None


def speech_model_now(planned: str, free_gib: float | None, llm_need_gib: float | None = 0.0,
                     resident_gib: float = 0.0) -> str:
    """
    The Whisper to load when the microphone is pressed: the large one when it fits in what is
    free right now beside the language model, otherwise the one planned.

    The language model may not be in memory at that moment: Ollama unloads a model after five
    idle minutes, and the free memory then includes the room it needs to come back, which the
    first spoken word does (found in review). So what it still needs beyond what Ollama holds
    (`resident_gib`) is set aside first. A size that is not known, or free memory that cannot be
    read, keeps the plan.
    """
    large = "large-v3-turbo"
    if planned == large or free_gib is None or llm_need_gib is None:
        return planned
    room = free_gib - max(0.0, llm_need_gib - resident_gib)
    return large if WHISPER_GIB[large] + HEADROOM_GIB <= room else planned


def query_free_vram_gib() -> tuple[float, float] | None:
    """
    (free, total) GiB on GPU 0 from nvidia-smi, or None if unavailable.

    nvidia-smi is used rather than torch.cuda.mem_get_info() because the latter
    creates a CUDA context in this process, which itself occupies a few hundred
    megabytes of the memory being measured.
    """
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        )
    except Exception:  # noqa: BLE001 - absence of nvidia-smi is a normal case
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    free_mib, total_mib = (float(v) for v in out.stdout.strip().splitlines()[0].split(","))
    return free_mib / 1024, total_mib / 1024


def resident_vram_gib(payload: dict) -> float:
    """GiB of GPU memory held by the models listed in an Ollama /api/ps reply."""
    return sum(m.get("size_vram", 0) for m in payload.get("models", [])) / 2**30


# GPU memory a loaded model's runner holds beyond the size Ollama lists for it (its CUDA context and
# buffers), freed with the model. Measured with `python -m bench.vram --overhead` on the RTX 4060
# Laptop, Ollama 0.40, at 8k and 16k context; the lower of the two is kept.
RUNNER_GIB = {"qwen3.5:2b": 0.72, "qwen3.5:4b": 0.66, "qwen3.5:9b": 0.95,
               "mimo-v2.6:9b": 0.95}       # not measured apart: the same architecture and size
# Any other model: the smallest overhead measured, so an unknown one is not counted too generously.
RUNNER_DEFAULT_GIB = 0.65


def reclaimable_vram_gib(payload: dict) -> float:
    """
    GiB the models in an Ollama /api/ps reply would give back if unloaded: their listed size plus
    their runner's own memory. Counting only the listed size made a restart within Ollama's five
    idle minutes see 6.10 GiB free where a cold start saw 7.07, and plan the 9B with the small
    Whisper instead of the large one (measured).
    """
    total = 0
    for model in payload.get("models", []):
        on_gpu = model.get("size_vram", 0)
        if on_gpu:
            name = base_name(model.get("name", ""))     # a text-only copy runs like its model
            total += on_gpu + RUNNER_GIB.get(name, RUNNER_DEFAULT_GIB) * 2**30
    return total / 2**30


def _ollama_url(base_url: str | None) -> str:
    """The server Halcyon's requests go to, so that the memory is read, and freed, on that one."""
    if base_url is None:
        import config

        base_url = config.OLLAMA_BASE_URL
    return base_url.rstrip("/")


def _plain(name: str | None) -> str:
    """A model's name as the user would write it: Ollama adds ":latest" where no tag was given."""
    return base_name(name or "").removesuffix(":latest")


def _own_models(named: str | None) -> set[str]:
    """Every model Halcyon loads: the ladder's, Deep mode's, and the ones the user named for it."""
    from core.packs import PACKS, env_model

    own = {*LLM_GIB, *(pack.deep_model for pack in PACKS), env_model(os.environ), named}
    return {_plain(name) for name in own if name}


def unload_split_models(base_url: str | None = None, wait: float = 10.0, named: str | None = None) -> list[str]:
    """
    Ask Ollama to let go of Halcyon's own models that it keeps partly on the processor, before the
    free memory is read at a start. Their listed size cannot be used: for Deep mode's 26B model
    Ollama 0.40.24 listed 1.1 GiB on the card where unloading it freed 6.3. So Halcyon, started again
    within five minutes of Deep mode, took the card for full and stopped with "qwen3.5:2b is not
    installed" (found on 1 January 2027).

    A model only another program uses is left alone: Ollama does not say whether it is busy. `named`
    is the model the user chose for this start, which may be none of the usual ones. All of
    this takes `wait` seconds at most, and a model that could not be unloaded is not waited for: the
    memory is then planned as it is (all three found in review of #45).
    """
    own, deadline = _own_models(named), time.monotonic() + wait

    def left() -> float:
        return max(0.1, deadline - time.monotonic())

    def split() -> set[str]:
        models = (_ollama_ps(base_url, min(2.0, left())) or {}).get("models") or []
        return {m["name"] for m in models if _plain(m.get("name")) in own
                and 0 < m.get("size_vram", 0) < m.get("size", 0)}

    asked = set()
    for name in sorted(split()):
        if time.monotonic() >= deadline:
            break
        request = urllib.request.Request(_ollama_url(base_url) + "/api/generate", method="POST",
                                         data=json.dumps({"model": name, "keep_alive": 0}).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(request, timeout=left()).close()
            asked.add(name)
        except Exception:  # noqa: BLE001 - see above
            pass
    while asked & split() and time.monotonic() < deadline:
        time.sleep(0.2)
    return sorted(asked)


def _ollama_ps(base_url: str | None, timeout: float) -> dict | None:
    try:
        with urllib.request.urlopen(_ollama_url(base_url) + "/api/ps", timeout=timeout) as reply:
            return json.load(reply)
    except Exception:  # noqa: BLE001 - Ollama not running is a normal case
        return None


def ollama_reclaimable_gib(base_url: str | None = None, timeout: float = 2.0) -> float:
    """What unloading Ollama's idle models would free (see reclaimable_vram_gib), 0.0 if it cannot be asked."""
    payload = _ollama_ps(base_url, timeout)
    return reclaimable_vram_gib(payload) if payload else 0.0


def ollama_resident_gib(base_url: str | None = None, timeout: float = 2.0) -> float:
    """
    GPU memory currently held by models Ollama has loaded, 0.0 if it cannot be asked.

    Ollama keeps a model in memory for minutes after its last request. That
    memory counts as "used" in nvidia-smi, but it is not lost: Ollama reuses it
    for the same model and evicts idle models to make room for another. Counting
    it as unavailable made a restart within that window plan for the CPU. The
    placement check after loading is the safety net if this turns out optimistic.

    This is the size Ollama lists, in the same units as LLM_GIB: right for "how much of the
    language model is already in memory". For "how much would unloading free", the planner's
    question, use ollama_reclaimable_gib.
    """
    payload = _ollama_ps(base_url, timeout)
    return resident_vram_gib(payload) if payload else 0.0
