"""
Tests for the VRAM planner (core/vram.py).

No GPU is needed to test what the planner would choose for one: the free
memory is just a number. The calibration tests pin the planner to outcomes
that were actually observed on real hardware.
"""

import pytest

from core.vram import (
    HEADROOM_GIB,
    LADDER,
    LLM_GIB,
    PLANS_BY_NAME,
    PREDECESSOR,
    RUNNER_GIB,
    TYPING_LADDER,
    WHISPER_GIB,
    Plan,
    choose,
    fits,
    step_down,
)

# Free VRAM measured on the development machine (RTX 4060 Laptop, 8 GB) with
# nothing loaded. It varied between runs with what else was open.
FREE_ON_DEV_CARD = (7.07, 7.16)


# ------------------------------------------------------------ calibration

@pytest.mark.parametrize("free", FREE_ON_DEV_CARD)
def test_chooses_the_configuration_measured_to_fit_the_dev_card(free):
    # 19 December 2026: the text-only 9B at 16k ran 100% on the GPU beside the large Whisper.
    plan, _ = choose(free)
    assert plan == Plan("mimo-v2.6:9b", 16384, "large-v3-turbo")


@pytest.mark.parametrize("free", FREE_ON_DEV_CARD)
def test_leaves_the_configuration_with_too_little_room_on_the_dev_card(free):
    # 9B at 32k beside the large Whisper also loaded fully, with 0.6 GiB of the card left:
    # less than the headroom, and a browser takes that much. The planner leaves it out.
    assert not fits(Plan("mimo-v2.6:9b", 32768, "large-v3-turbo"), free)


# ------------------------------------------------------------ other cards
# Typical free VRAM: total minus what the desktop and other programs hold.

@pytest.mark.parametrize("card, free, expected", [
    ("RTX 3050 4 GB", 3.3, "gpu-2b-8k-small"),
    ("RTX 3060 Laptop 6 GB", 5.2, "gpu-4b-8k"),
    ("RTX 4060 Laptop 8 GB", 7.07, "gpu-9b-16k"),
    ("RTX 3060 12 GB", 11.2, "gpu-9b-32k"),
    ("RTX 4080 16 GB", 15.2, "gpu-9b-32k"),
    ("RTX 4090 24 GB", 23.2, "gpu-27b-32k"),
    ("RTX 5090 32 GB", 31.2, "gpu-27b-32k"),
])
def test_each_card_gets_the_best_configuration_that_fits(card, free, expected):
    plan, _ = choose(free)
    assert plan is not None, card
    assert plan.name == expected, card
    assert plan.needed_gib + HEADROOM_GIB <= free, card


def test_a_card_too_small_for_anything_gets_no_gpu_plan():
    plan, best = choose(2.0)
    assert plan is None and best is None


def test_more_memory_never_gives_a_worse_plan():
    # Walk free memory upwards; the chosen rung may only move up the ladder.
    previous = len(LADDER)
    for tenths in range(20, 340):
        plan, _ = choose(tenths / 10)
        rank = LADDER.index(plan) if plan else len(LADDER)
        assert rank <= previous, f"{tenths / 10} GiB chose a worse plan than less memory did"
        previous = rank


# ------------------------------------------------------------ installed models

def test_only_installed_models_are_chosen_and_a_better_one_is_suggested():
    plan, best = choose(23.2, installed={"qwen3.5:9b", "qwen3.5:2b"})
    assert plan.llm_model == "qwen3.5:9b"
    assert best.llm_model == "qwen3.5:27b"


def test_a_machine_set_up_with_the_earlier_9b_model_goes_on_using_it():
    # Updating Halcyon must not leave it without a model, nor pick a smaller one.
    plan, best = choose(7.07, installed={"qwen3.5:9b", "qwen3.5:2b"})
    assert plan == Plan("qwen3.5:9b", 16384, "large-v3-turbo")
    assert best == Plan("mimo-v2.6:9b", 16384, "large-v3-turbo")
    assert choose(7.07, installed={"qwen3.5:9b", "mimo-v2.6:9b"})[0] == best      # both: the new one
    # It steps down like any other rung, though it is not in the ladder itself.
    assert step_down(plan, {"qwen3.5:9b"}) == Plan("qwen3.5:9b", 8192, "large-v3-turbo")
    assert step_down(plan, {"qwen3.5:9b", "qwen3.5:2b"}, TYPING_LADDER) == Plan("qwen3.5:9b", 8192, "large-v3-turbo")


def test_the_earlier_model_needs_the_same_memory():
    for model, earlier in PREDECESSOR.items():
        assert LLM_GIB[model] == LLM_GIB[earlier] and RUNNER_GIB[model] == RUNNER_GIB[earlier]


def test_when_nothing_suitable_is_installed_no_plan_is_chosen():
    plan, best = choose(7.07, installed={"some-other-model:7b"})
    assert plan is None
    assert best is not None  # the card could run something if it were pulled


# ------------------------------------------------------------ stepping down

def test_step_down_moves_to_the_next_rung():
    assert step_down(PLANS_BY_NAME["gpu-9b-16k"]) == PLANS_BY_NAME["gpu-9b-8k"]


def test_step_down_can_change_the_speech_model_too():
    # Whisper is loaded after the language model is checked, so a spilled
    # 4B + large Whisper may fall back to 4B + small Whisper.
    assert step_down(PLANS_BY_NAME["gpu-4b-8k"]) == PLANS_BY_NAME["gpu-4b-8k-small"]


def test_step_down_skips_models_that_are_not_installed():
    lower = step_down(PLANS_BY_NAME["gpu-9b-8k"], installed={"qwen3.5:2b"})
    assert lower.llm_model == "qwen3.5:2b"


def test_bottom_rung_has_nothing_below():
    assert step_down(LADDER[-1]) is None


# ------------------------------------------------------------ table integrity

def test_plan_names_are_unique():
    # Two plans once shared the name "gpu-4b-8k"; lookups by name would have
    # silently returned the wrong one.
    names = [p.name for p in LADDER]
    assert len(names) == len(set(names))


def test_every_rung_has_measurements_for_its_models():
    for plan in LADDER:
        assert plan.num_ctx in LLM_GIB[plan.llm_model]
        assert plan.stt_model in WHISPER_GIB


def test_ladder_is_ordered_from_most_to_least_memory_within_each_model():
    for model in {p.llm_model for p in LADDER}:
        sizes = [p.needed_gib for p in LADDER if p.llm_model == model]
        assert sizes == sorted(sizes, reverse=True), model


def test_unmeasured_model_is_flagged_as_an_estimate():
    assert Plan("qwen3.5:27b", 8192, "large-v3-turbo").estimated
    assert not Plan("mimo-v2.6:9b", 8192, "large-v3-turbo").estimated


# ------------------------------------------------ memory held by an idle Ollama model

def test_memory_held_by_loaded_models_is_summed():
    from core.vram import resident_vram_gib

    payload = {"models": [{"name": "a", "size_vram": 5 * 2**30}, {"name": "b", "size_vram": 2**30}]}
    assert resident_vram_gib(payload) == 6.0


def test_no_loaded_models_hold_nothing():
    from core.vram import resident_vram_gib

    assert resident_vram_gib({}) == 0.0
    assert resident_vram_gib({"models": []}) == 0.0


@pytest.fixture
def ollama():
    """A server that lists `models` and lets go of each when asked to, unless it is in `refuses`."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    models, asked, refuses = [], [], set()

    class Ollama(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def answer(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self.answer({"models": models})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(request)
            if request["model"] in refuses:
                self.send_error(500)
                return
            models[:] = [m for m in models if m["name"] != request["model"]]
            self.answer({"done": True})

    server = HTTPServer(("127.0.0.1", 0), Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield type("Running", (), {"url": f"http://127.0.0.1:{server.server_port}", "models": models, "asked": asked, "refuses": refuses})
    server.shutdown()
    server.server_close()


DEEP = {"name": "gemma4:26b-a4b", "size": 17 * 2**30, "size_vram": 2**30}


def test_a_model_left_partly_on_the_processor_is_let_go_before_the_memory_is_read(ollama):
    """After Deep mode Ollama listed 1.1 GiB where 6.3 were held, and a new start asked for a model nobody has."""
    from core.vram import unload_split_models
    ollama.models += [DEEP,
                      {"name": "mimo-v2.6:9b", "size": 5 * 2**30, "size_vram": 5 * 2**30},   # all on the card: counted right
                      {"name": "bge-m3", "size": 2**30, "size_vram": 0}]                     # none on the card: in nobody's way
    assert unload_split_models(ollama.url) == ["gemma4:26b-a4b"]
    assert ollama.asked == [{"model": "gemma4:26b-a4b", "keep_alive": 0}]
    assert unload_split_models(ollama.url) == [] and len(ollama.asked) == 1


def test_only_halcyons_own_models_are_let_go(ollama):
    """Another program may be using the others: Ollama does not say (found in review of #45)."""
    from core.vram import unload_split_models
    ollama.models += [{**DEEP, "name": "llama4:scout"}, {**DEEP, "name": "mimo-v2.6:9b-text"}]
    assert unload_split_models(ollama.url) == ["mimo-v2.6:9b-text"] and len(ollama.models) == 1


def test_a_model_the_user_named_for_halcyon_is_its_own_too(ollama, monkeypatch):
    """HALCYON_DEEP_MODEL and --model name models that are in no list (found in review of #46)."""
    from core.vram import unload_split_models
    monkeypatch.setenv("HALCYON_DEEP_MODEL", "my-text")          # its own name, not a text-only copy
    ollama.models += [{**DEEP, "name": name} for name in ("my-text:latest", "my-own:7b", "theirs:7b")]
    assert unload_split_models(ollama.url, named="my-own:7b") == ["my-own:7b", "my-text:latest"]
    assert [m["name"] for m in ollama.models] == ["theirs:7b"]


@pytest.mark.parametrize(("arguments", "asked"), [(["--info"], []), ([], ["my-own:7b"])])
def test_only_looking_at_the_computer_lets_go_of_nothing(arguments, asked, monkeypatch):
    """--info showed the profile and had unloaded a model on the way (found in review of #47)."""
    from core import vram
    from voice import cli
    asked_for = []
    monkeypatch.setattr(vram, "unload_split_models", lambda named: asked_for.append(named))

    def looked():
        raise SystemExit(0)
    monkeypatch.setattr(cli, "detect", looked)
    monkeypatch.setattr("sys.argv", ["halcyon", "--llm", "--model", "my-own:7b", *arguments])
    with pytest.raises(SystemExit):
        cli.main()
    assert asked_for == asked


def test_a_model_that_cannot_be_let_go_does_not_hold_up_the_start(ollama):
    """It was waited for until the ten seconds were over (found in review of #45)."""
    import time

    from core.vram import unload_split_models
    ollama.models.append(DEEP)
    ollama.refuses.add(DEEP["name"])
    began = time.monotonic()
    assert unload_split_models(ollama.url) == [] and time.monotonic() - began < 5


def test_the_memory_is_read_and_freed_on_the_server_the_requests_go_to(ollama, monkeypatch):
    """Not on the one of OLLAMA_HOST, which no request of Halcyon's goes to (found in review of #45)."""
    import config
    from core.vram import ollama_resident_gib, unload_split_models
    monkeypatch.setattr(config, "OLLAMA_BASE_URL", ollama.url)
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:9")
    ollama.models.append(DEEP)
    assert ollama_resident_gib() == 1.0
    assert unload_split_models() == ["gemma4:26b-a4b"]


def test_an_unreachable_ollama_counts_as_zero():
    from core.vram import ollama_resident_gib

    # Port 9 (discard) refuses connections; a normal "Ollama is not running" case.
    assert ollama_resident_gib("http://127.0.0.1:9", timeout=0.5) == 0.0


def test_unloading_a_model_also_frees_its_runner():
    from core.vram import RUNNER_DEFAULT_GIB, RUNNER_GIB, ollama_reclaimable_gib, reclaimable_vram_gib

    payload = {"models": [{"name": "qwen3.5:9b", "size_vram": 5 * 2**30},
                          {"name": "someone-else:7b", "size_vram": 2**30},
                          {"name": "on-the-cpu:1b", "size_vram": 0}]}       # no runner on the GPU
    assert reclaimable_vram_gib(payload) == pytest.approx(6 + RUNNER_GIB["qwen3.5:9b"] + RUNNER_DEFAULT_GIB)
    assert reclaimable_vram_gib({}) == 0.0
    assert ollama_reclaimable_gib("http://127.0.0.1:9", timeout=0.5) == 0.0


def test_a_restart_while_the_9b_is_loaded_plans_like_a_cold_start():
    """
    Measured on the 8 GB card: 7.07 GiB free cold; with the 9B still loaded, 0.87 free and
    5.26 listed by Ollama. Counting only the listed size gave 6.13 and the small Whisper.
    """
    from core.vram import reclaimable_vram_gib

    installed = {"qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b"}
    cold, _ = choose(7.07, installed, TYPING_LADDER)
    loaded = {"models": [{"name": "qwen3.5:9b", "size_vram": int(5.26 * 2**30)}]}
    warm, _ = choose(0.87 + reclaimable_vram_gib(loaded), installed, TYPING_LADDER)
    assert warm == cold and cold.name == "gpu-9b-16k"


# ------------------------------------------------- the window: typing first

from core.vram import TYPING_LADDER, speech_model_now  # noqa: E402

QWEN = {"qwen3.5:9b", "qwen3.5:4b", "qwen3.5:2b"}


def test_with_a_busy_desktop_typing_keeps_the_9b_model_with_the_small_whisper():
    """6.4 GB free (a browser open): 9B + large Whisper does not fit, 9B + small does."""
    assert choose(6.4, QWEN)[0].name == "gpu-4b-8k"                            # speaking first
    assert choose(6.4, QWEN, TYPING_LADDER)[0].name == "gpu-9b-16k-small"      # typing first


def test_with_the_memory_the_window_found_the_9b_model_now_keeps_the_large_whisper():
    """6.7 GB free: it missed by 0.05 GB with the old figures; the text-only copy is smaller."""
    assert choose(6.7, QWEN)[0].name == choose(6.7, QWEN, TYPING_LADDER)[0].name == "gpu-9b-8k"


def test_typing_still_takes_the_large_whisper_when_it_fits():
    """7.1 GB was the usual free memory: the window kept the large Whisper, and still does."""
    assert choose(7.1, QWEN, TYPING_LADDER)[0].name == "gpu-9b-16k"


def test_typing_never_trades_the_large_whisper_for_a_longer_context():
    for free in [x / 10 for x in range(30, 200)]:
        plan = choose(free, QWEN, TYPING_LADDER)[0]
        voice = choose(free, QWEN)[0]
        if plan and voice and plan.llm_model == voice.llm_model:
            assert plan == voice, free


def test_the_typing_ladder_keeps_every_voice_rung_in_order():
    names = [p.name for p in TYPING_LADDER]
    assert [n for n in names if n in {p.name for p in LADDER}] == [p.name for p in LADDER]
    assert len(names) == len(set(names))
    assert all(p.name in PLANS_BY_NAME for p in TYPING_LADDER)


def test_a_typing_plan_that_spills_steps_to_a_smaller_language_model():
    """Found in review of #7: 9b-8k -> 9b-8k-small reloaded the same model to spill again."""
    assert step_down(PLANS_BY_NAME["gpu-9b-16k"], QWEN, TYPING_LADDER).name == "gpu-9b-8k"
    assert step_down(PLANS_BY_NAME["gpu-9b-8k"], QWEN, TYPING_LADDER).name == "gpu-4b-8k"
    assert step_down(PLANS_BY_NAME["gpu-9b-8k-small"], QWEN).name == "gpu-4b-8k"
    assert step_down(PLANS_BY_NAME["gpu-9b-16k"], QWEN).name == "gpu-9b-8k"        # voice: unchanged
    assert step_down(PLANS_BY_NAME["gpu-4b-8k"]).name == "gpu-4b-8k-small"         # voice: unchanged


@pytest.mark.parametrize("free, expected", [
    (WHISPER_GIB["large-v3-turbo"] + HEADROOM_GIB, "large-v3-turbo"),
    (WHISPER_GIB["large-v3-turbo"] + HEADROOM_GIB - 0.01, "small"),
    (None, "small"),
])
def test_the_microphone_gets_the_large_whisper_only_when_it_fits_beside_the_loaded_model(free, expected):
    assert speech_model_now("small", free) == expected


def test_a_plan_with_the_large_whisper_keeps_it():
    assert speech_model_now("large-v3-turbo", 0.1) == "large-v3-turbo"


def test_the_microphone_after_an_idle_unload_keeps_room_for_the_model_to_come_back():
    """Found in review of #7: Ollama unloads an idle model; its freed memory is not Whisper's."""
    nine = LLM_GIB["qwen3.5:9b"][8192]
    free_while_loaded, free_after_unload = 0.44, 0.44 + nine
    assert speech_model_now("small", free_while_loaded, nine, resident_gib=nine) == "small"
    assert speech_model_now("small", free_after_unload, nine, resident_gib=0.0) == "small"
    assert speech_model_now("small", 3.0, nine, resident_gib=nine) == "large-v3-turbo"
    assert speech_model_now("small", 3.0, None, resident_gib=nine) == "small"     # unknown model size


def test_the_benchmark_measures_the_copy_the_window_uses():
    """Found in review of #35: the full model was measured where its text-only copy is what runs."""
    from bench.vram import to_measure

    names = ["mimo-v2.6:9b-text", "mimo-v2.6:9b", "qwen3.5:4b", "bonsai-2:9b-text", "bonsai-2:9b"]
    assert to_measure(names) == ["qwen3.5:4b", "mimo-v2.6:9b-text"]
