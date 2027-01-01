"""
Tests for setup (installer/). The machine is a description and every command goes through one
method, so what setup would download and run is checked without a GPU, a network or Ollama.
"""

import hashlib
import re
import string
from pathlib import Path

import pytest

from core.vram import LADDER, TYPING_LADDER
from installer.check import problems
from installer.machine import cached_speech, hub_cache, parse_nvidia_smi
from installer.main import SUPPORTED, Installer, StepFailed  # noqa: F401
from installer.plan import (
    LLM_DOWNLOAD_GB,
    TORCH_CPU_INDEX,
    TORCH_CUDA_INDEX,
    WHISPER_DOWNLOAD_GB,
    Gpu,
    Machine,
    make_plan,
)
from installer.text import TEXT, yes
from voice.models import SUPERTONIC_FILES

ROOT = Path(__file__).resolve().parent.parent
RTX_4060 = Gpu("NVIDIA GeForce RTX 4060 Laptop GPU", 7.996, 7.07, (591, 44))


def machine(gpu=RTX_4060, **kw):
    values = {"ollama": True, "winget": True, "free_disk_gb": 100.0}
    values.update(kw)
    return Machine(gpu=gpu, **values)


# ------------------------------------------------------------ the plan

def test_the_dev_card_gets_what_the_window_chooses_and_the_cuda_wheels():
    plan = make_plan(machine())
    assert (plan.profile, plan.llm_model) == ("gpu-9b-16k", "mimo-v2.6:9b")
    assert plan.whisper == ("large-v3-turbo", "small")      # a busier start takes the small one
    assert plan.cuda and plan.torch_index == TORCH_CUDA_INDEX
    assert [d.what for d in plan.downloads] == ["packages", "mimo-v2.6:9b", "whisper-large-v3-turbo",
                                                "whisper-small", "voices"]


def test_a_busy_desktop_during_setup_does_not_shrink_the_plan():
    """Measured: 6.4-6.5 GB free with a browser open while setup ran; 7.07 with the desktop alone."""
    busy = Gpu(RTX_4060.name, RTX_4060.total_gib, 6.4, RTX_4060.driver)
    assert make_plan(machine(busy)).profile == make_plan(machine()).profile == "gpu-9b-16k"


def test_a_plan_with_the_small_whisper_also_fetches_the_large_one_the_microphone_may_take():
    plan = make_plan(machine(Gpu("RTX 3050", 4.0, 3.3, (591, 44))))
    assert plan.profile == "gpu-2b-8k-small"
    assert plan.whisper == ("small", "large-v3-turbo")


def test_no_nvidia_card_gets_the_processor_setup_and_the_small_cpu_wheels():
    plan = make_plan(machine(gpu=None))
    assert (plan.profile, plan.llm_model, plan.whisper) == ("battery", "qwen3.5:2b", ("base",))
    assert not plan.cuda and plan.torch_index == TORCH_CPU_INDEX
    assert plan.notes == ()


def test_a_card_too_small_for_any_model_runs_on_the_processor_and_says_why():
    plan = make_plan(machine(Gpu("GT 1030", 2.0, 1.5, (591, 44))))
    assert not plan.cuda and plan.llm_model == "qwen3.5:2b"
    assert plan.notes == ("gpu_too_small",)


def test_an_old_driver_gets_the_processor_plan_and_says_why():
    plan = make_plan(machine(Gpu(RTX_4060.name, 7.996, 7.07, (472, 12))))
    assert not plan.cuda and plan.llm_model == "qwen3.5:2b" and plan.notes == ("driver",)
    assert plan.torch_index == TORCH_CPU_INDEX               # no 2.6 GB CUDA download for nothing
    assert Gpu("x", 8, 7, (528, 33)).driver_ok and not Gpu("x", 8, 7, (528, 24)).driver_ok


def test_what_is_already_here_is_not_counted_again():
    plan = make_plan(machine(pulled=frozenset({"mimo-v2.6:9b"}),
                             cached=frozenset({"whisper-large-v3-turbo", "whisper-small", "voices"})))
    assert [d.what for d in plan.downloads] == ["packages"]


def test_an_update_keeps_the_earlier_9b_model_and_downloads_no_other():
    plan = make_plan(machine(pulled=frozenset({"qwen3.5:9b"})))
    assert plan.llm_model == "qwen3.5:9b"
    assert "mimo-v2.6:9b" not in [d.what for d in plan.downloads]
    both = make_plan(machine(pulled=frozenset({"qwen3.5:9b", "mimo-v2.6:9b"})))
    assert both.llm_model == "mimo-v2.6:9b"


def test_a_repair_run_does_not_charge_the_installed_packages_against_the_disk_again():
    fresh = make_plan(machine(free_disk_gb=3.0, pulled=frozenset({"mimo-v2.6:9b"}),
                              cached=frozenset({"whisper-large-v3-turbo", "whisper-small", "voices"})))
    assert "disk" in fresh.notes
    repair = make_plan(machine(free_disk_gb=3.0, packages=True, pulled=frozenset({"mimo-v2.6:9b"}),
                               cached=frozenset({"whisper-large-v3-turbo", "whisper-small", "voices"})))
    assert repair.notes == () and repair.disk_gb == 0


def test_a_computer_without_ollama_downloads_it_and_without_winget_is_told_where_to_get_it():
    plan = make_plan(machine(ollama=False))
    assert "ollama" in [d.what for d in plan.downloads] and plan.notes == ()
    assert make_plan(machine(ollama=False, winget=False)).notes == ("no_winget",)


def test_a_missing_webview2_runtime_is_named_before_anything_is_downloaded():
    from installer.machine import WEBVIEW2_KEYS, webview2_version

    assert make_plan(machine(webview2=False)).notes == ("webview2",)

    def registry(values):
        def read(hive, key):
            if (hive, key) in values:
                return values[(hive, key)]
            raise OSError("no such key")
        return read

    user_key = WEBVIEW2_KEYS[-1]                              # installed for this user only
    assert user_key[0] == "HKEY_CURRENT_USER"
    assert webview2_version(registry({user_key: "158.0.4370.61"})) == "158.0.4370.61"
    assert webview2_version(registry({user_key: "0.0.0.0"})) is None      # left by an uninstall
    assert webview2_version(registry({})) is None


def test_too_little_disk_is_found_before_anything_is_downloaded():
    plan = make_plan(machine(free_disk_gb=5.0))
    assert "disk" in plan.notes
    assert plan.disk_gb > 5.0


def test_every_model_setup_can_choose_has_a_download_size():
    for rung in {*LADDER, *TYPING_LADDER}:
        assert rung.llm_model in LLM_DOWNLOAD_GB, rung
        assert rung.stt_model in WHISPER_DOWNLOAD_GB, rung
    for free in [x / 4 for x in range(0, 140)]:
        plan = make_plan(machine(Gpu("card", free + 0.9, free, (591, 44))))
        assert plan.download_gb > 0


# ------------------------------------------------------------ reading the machine

def test_nvidia_smi_output_is_read_in_gib():
    name, total, free, driver = parse_nvidia_smi("NVIDIA GeForce RTX 4060 Laptop GPU, 8188, 7240, 591.44\n")
    assert name == "NVIDIA GeForce RTX 4060 Laptop GPU"
    assert total == pytest.approx(7.996, abs=0.001) and free == pytest.approx(7.07, abs=0.01)
    assert driver == (591, 44)
    assert parse_nvidia_smi("A, 8188, 7000, 591.44\nB, 24564, 24000, 591.44")[0] == "A"   # GPU 0
    assert parse_nvidia_smi("") is None
    assert parse_nvidia_smi("No devices were found") is None
    assert parse_nvidia_smi("X, [N/A], 100, 591.44") is None


def test_speech_models_already_downloaded_are_found_where_huggingface_keeps_them(tmp_path, monkeypatch):
    hub = tmp_path / "hf"
    snap = hub / "models--Systran--faster-whisper-small" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"x")
    (hub / "models--Systran--faster-whisper-base" / "snapshots" / "abc").mkdir(parents=True)  # no weights
    files = [tmp_path / "models" / "supertonic-3" / name for name in SUPERTONIC_FILES]
    monkeypatch.setattr("voice.models.SUPERTONIC_FILES", dict.fromkeys(SUPERTONIC_FILES, hashlib.sha256(b"x").hexdigest()))
    for file in files[1:]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x")
    # A voice with a file missing is not ready: the speech step would fetch it (review).
    assert cached_speech(tmp_path, {"HF_HUB_CACHE": str(hub)}) == {"whisper-small"}
    files[0].write_bytes(b"cut short")
    assert cached_speech(tmp_path, {"HF_HUB_CACHE": str(hub)}) == {"whisper-small"}
    files[0].write_bytes(b"x")
    assert cached_speech(tmp_path, {"HF_HUB_CACHE": str(hub)}) == {"whisper-small", "voices"}
    assert hub_cache({"HF_HOME": str(tmp_path)}) == tmp_path / "hub"


# ------------------------------------------------------------ the steps

class FakeInstaller(Installer):
    """Records commands instead of running them. `ready` names the checks that pass already."""

    def __init__(self, root, plan, *, ready=(), fail=None, ollama="C:/Ollama/ollama.exe",
                 server=True, answers=(), assume_yes=False):
        self.lines, self.calls, self.started, self.probes = [], [], [], []
        self.ready, self.fail, self._ollama, self.server = set(ready), fail, ollama, server
        self.answers = list(answers)
        super().__init__(root, plan, "en", assume_yes=assume_yes, ask=self._answer,
                         out=self.lines.append, log=root / "install.log")
        if "venv" in self.ready:
            self.python.parent.mkdir(parents=True)
            self.python.write_text("")

    def _answer(self, question):
        self.lines.append(question)
        return self.answers.pop(0) if self.answers else ""

    def call(self, cmd, *, quiet=False, env=None, tee=False):
        cmd = [str(c) for c in cmd]
        line = " ".join(cmd)
        if quiet:      # a check
            self.probes.append(cmd)
            checks = {"sys.version_info": "venv", "pip.__version__": "pip", "torch.version.cuda": "torch",
                      "--check": "speech"}
            for marker, name in checks.items():
                if marker in line:
                    return 0 if name in self.ready else 1
            return 0 if "import torch" in line and "torch-present" in self.ready else 1
        self.calls.append(cmd)
        if cmd[:2] == ["winget", "install"]:
            self._ollama = "C:/Ollama/ollama.exe"
        return 1 if self.fail and self.fail in line else 0

    def output(self, cmd):
        return "2.14.1+cu126"

    def start(self, cmd):
        self.started.append([str(c) for c in cmd])
        if "serve" in cmd:
            self.server = True

    def find_ollama(self):
        return self._ollama

    def has_winget(self):
        return True

    def ollama_models(self):
        return frozenset({"mimo-v2.6:9b"} if "model" in self.ready else ()) if self.server else None

    def sleep(self, seconds):
        pass


def names(calls):
    out = []
    for cmd in calls:
        line = " ".join(cmd)
        for marker, name in (("-m venv", "venv"), ("--upgrade pip", "pip"), ("install torch", "torch"), ("-r requirements.txt", "packages"),
                             ("winget install", "winget"), (" pull ", "pull"), ("installer.speech", "speech"),
                             ("CreateShortcut", "shortcut"), ("installer.check", "check")):
            if marker in line:
                out.append(name)
    return out


def test_the_check_asks_for_the_model_the_plan_downloaded_and_the_card(tmp_path):
    cuda = FakeInstaller(tmp_path, make_plan(machine()))
    cuda.check()
    assert cuda.calls[-1][-3:] == ["installer.check", "--cuda", "mimo-v2.6:9b"]
    cpu = FakeInstaller(tmp_path, make_plan(machine(gpu=None)))
    cpu.check()
    assert cpu.calls[-1][-2:] == ["installer.check", "qwen3.5:2b"]


def test_the_check_fails_when_torch_cannot_use_the_card_or_the_model_is_missing():
    ok = {"mimo-v2.6:9b"}
    assert problems(True, True, "mimo-v2.6:9b", ok, "mimo-v2.6:9b") == ([], [])
    assert problems(False, False, "qwen3.5:2b", {"qwen3.5:2b"}, "qwen3.5:2b") == ([], [])
    assert "PyTorch" in problems(True, False, "mimo-v2.6:9b", ok, "mimo-v2.6:9b")[0][0]
    assert "Ollama does not answer" in problems(True, True, "mimo-v2.6:9b", None, "qwen3.5:2b")[0][0]
    assert "not in Ollama" in problems(True, True, "mimo-v2.6:9b", set(), "qwen3.5:2b")[0][0]
    # A busy card right now is only a note: the window plans again at every start.
    errors, warnings = problems(True, True, "mimo-v2.6:9b", ok | {"qwen3.5:2b"}, "qwen3.5:2b")
    assert errors == [] and "busy" in warnings[0]
    # ...but when the model it would fall back to is not there, say what to do (review).
    errors, warnings = problems(True, True, "mimo-v2.6:9b", ok, "qwen3.5:2b")
    assert errors == [] and "ollama pull qwen3.5:2b" in warnings[0]


def test_torch_older_than_requirements_is_not_taken_as_installed(tmp_path):
    from installer.main import torch_minimum

    (tmp_path / "requirements.txt").write_text("numpy<2\ntorch>=2.4.0   # CUDA build\n", encoding="utf-8")
    assert torch_minimum(tmp_path) == (2, 4, 0)
    assert torch_minimum(tmp_path / "none") == (0,)
    fake = FakeInstaller(tmp_path, make_plan(machine()))
    fake.torch_done()
    probe = " ".join(fake.probes[-1])
    assert "torch.__version__" in probe and "(2, 4, 0)" in probe


def test_plan_and_uninstall_cannot_be_asked_together(capsys):
    from installer.main import main

    with pytest.raises(SystemExit):
        main(["--plan", "--uninstall"])


def test_setup_and_its_ollama_commands_use_the_windows_server(monkeypatch):
    from installer.machine import OLLAMA_HOST, OLLAMA_URL

    import config

    assert config.OLLAMA_BASE_URL.replace("localhost", "127.0.0.1") == OLLAMA_URL == f"http://{OLLAMA_HOST}"


def test_a_fresh_setup_runs_every_step_in_order(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), answers=["n"])
    assert fake.run() == 0
    expected = ["venv", "pip", "torch", "packages", "pull", "speech", "check"]
    if __import__("os").name == "nt":
        expected.insert(6, "shortcut")
    assert names(fake.calls) == expected
    assert fake.started == []        # the window was not opened: the answer was no


def test_torch_comes_only_from_the_pytorch_index_and_is_pinned_for_the_rest(tmp_path):
    """Resolved 1 December 2026: with the CUDA index as an extra index, pip took PyPI's CPU torch 2.15.0."""
    fake = FakeInstaller(tmp_path, make_plan(machine()), answers=["n"])
    fake.run()
    torch = next(c for c in fake.calls if "torch" in c and "install" in c)
    assert torch[torch.index("--index-url") + 1] == TORCH_CUDA_INDEX
    assert not any("--extra-index-url" in c for c in fake.calls)
    packages = next(c for c in fake.calls if "requirements.txt" in c)
    pins = Path(packages[packages.index("-c") + 1])
    assert pins.read_text(encoding="utf-8") == "torch==2.14.1+cu126\n"
    # Then faster-whisper alone, so PyAV and its GPL codecs are not installed (docs/LICENSES.md).
    alone = next(c for c in fake.calls if "requirements-no-deps.txt" in c)
    assert "--no-deps" in alone and fake.calls.index(alone) > fake.calls.index(packages)
    assert Path(alone[alone.index("-c") + 1]) == pins


def test_a_cpu_torch_left_from_an_earlier_run_is_replaced_by_the_cuda_one(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), ready={"venv", "torch-present"}, answers=["n"])
    fake.run()
    torch = next(c for c in fake.calls if "torch" in c and "install" in c)
    assert torch[-2:] == ["--force-reinstall", "--no-deps"]


def test_running_setup_again_skips_what_is_done(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"},
                         answers=["n"])
    assert fake.run() == 0
    assert "venv" not in names(fake.calls) and "pip" not in names(fake.calls) and "torch" not in names(fake.calls)
    assert "pull" not in names(fake.calls) and "speech" not in names(fake.calls)
    assert "packages" in names(fake.calls)     # always: requirements.txt may have changed since
    assert fake.lines.count("  already done") == 5


def test_an_old_pip_is_upgraded_before_torch_without_rebuilding_the_environment(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), ready={"venv"}, answers=["n"])
    assert fake.run() == 0
    assert names(fake.calls)[:2] == ["pip", "torch"]
    assert fake.calls[0][-4:] == ["pip", "install", "--upgrade", "pip"]


def test_a_text_only_copy_is_made_after_the_model_without_its_projector(tmp_path):
    model, projector, old = shows_a_projector(tmp_path)

    fake = Shows(tmp_path, make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"}, answers=["n"])
    assert fake.run() == 0
    create = next(c for c in fake.calls if "create" in c)
    assert create[-3:-1] == ["mimo-v2.6:9b-text", "-f"]
    assert Path(create[-1]).read_text(encoding="utf-8") == f"FROM {model}\nPARSER qwen3.5\n"

    again = Shows(tmp_path / "again", make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"},
                  answers=["n"], copy=model)
    assert again.run() == 0
    assert not any("create" in c for c in again.calls)

    # `ollama pull` brought newer weights; the copy still has the old ones: it is made again (review).
    stale = Shows(tmp_path / "stale", make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"},
                  answers=["n"], copy=old)
    assert stale.run() == 0
    assert any("create" in c for c in stale.calls)


class Shows(FakeInstaller):
    """`ollama show --modelfile`: the model with its projector, and (with `copy`) a copy of `copy`."""

    def __init__(self, *args, copy=None, **kwargs):
        self.copy = copy
        super().__init__(*args, **kwargs)

    def output(self, cmd):
        cmd = [str(c) for c in cmd]
        if "show" in cmd:
            if cmd[2].endswith("-text"):
                return f"FROM {self.copy}\nPARSER qwen3.5" if self.copy else ""
            return self.shown
        return super().output(cmd)

    def ollama_models(self):
        found = super().ollama_models()
        return found | {"mimo-v2.6:9b-text"} if found is not None and self.copy else found


def shows_a_projector(tmp_path):
    from test_textonly import blob

    model, projector, old = blob(tmp_path, "qwen35"), blob(tmp_path, "clip"), blob(tmp_path, "qwen35", "old")
    Shows.shown = f"FROM {model}\nFROM {projector}\nPARSER qwen3.5"
    return model, projector, old


def test_a_model_that_cannot_be_inspected_is_named_and_setup_goes_on(tmp_path):
    shows_a_projector(tmp_path)
    Shows.shown = f"FROM {tmp_path / 'elsewhere.gguf'}\nPARSER qwen3.5"       # not one of Ollama's blobs
    fake = Shows(tmp_path, make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"}, answers=["n"])
    assert fake.run() == 0
    assert not any("create" in c for c in fake.calls)
    assert any("could not be inspected" in line for line in fake.lines)

    Shows.shown = ""                                                            # `ollama show` failed
    failed = Shows(tmp_path / "show", make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"},
                   answers=["n"])
    assert failed.run() == 0
    assert any("could not be inspected" in line for line in failed.lines)


def test_a_model_without_a_projector_gets_no_copy(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), ready={"venv", "pip", "torch", "model", "speech"},
                         answers=["n"])
    assert fake.run() == 0
    assert not any("create" in c for c in fake.calls)


def test_a_failed_step_stops_setup_and_says_where_the_log_is(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), fail=" pull ")
    assert fake.run() == 1
    assert names(fake.calls)[-1] == "pull"
    assert any("install.log" in line for line in fake.lines)
    assert "step model failed" in (tmp_path / "install.log").read_text(encoding="utf-8")


def test_ollama_is_installed_with_winget_only_after_asking(tmp_path):
    plan = make_plan(machine(ollama=False))
    declined = FakeInstaller(tmp_path, plan, ollama=None, server=False, answers=["n"])
    assert declined.run() == 1
    assert "winget" not in names(declined.calls)
    assert any("Install Ollama with winget?" in line for line in declined.lines)

    accepted = FakeInstaller(tmp_path, plan, ollama=None, server=False, answers=["", "n"])
    assert accepted.run() == 0
    assert names(accepted.calls)[:5] == ["venv", "pip", "torch", "packages", "winget"]
    assert accepted.started[0][-1] == "serve"     # the server was started and answered


def test_an_ollama_server_that_never_answers_stops_setup(tmp_path):
    class Silent(FakeInstaller):
        def start(self, cmd):
            self.started.append(cmd)

    fake = Silent(tmp_path, make_plan(machine()), server=False)
    assert fake.run() == 1
    assert "pull" not in names(fake.calls)


def test_the_window_opens_at_the_end_when_asked(tmp_path):
    fake = FakeInstaller(tmp_path, make_plan(machine()), answers=[""])
    assert fake.run() == 0
    assert fake.started[-1][-2:] == ["-m", "ui"]
    assert "pythonw" in fake.started[-1][0] or "bin" in fake.started[-1][0]


def test_uninstall_asks_first_and_keeps_chats_and_models(tmp_path):
    (tmp_path / "venv").mkdir()
    keep = FakeInstaller(tmp_path, make_plan(machine()), answers=[""])      # the default is no
    assert keep.uninstall() == 1 and (tmp_path / "venv").exists()
    remove = FakeInstaller(tmp_path, make_plan(machine()), answers=["y"])
    assert remove.uninstall() == 0 and not (tmp_path / "venv").exists()
    assert any("ollama rm mimo-v2.6:9b" in line for line in remove.lines)


def test_uninstall_says_when_something_is_left(tmp_path, monkeypatch):
    import installer.main as main_module

    (tmp_path / "venv").mkdir()
    monkeypatch.setattr(main_module.shutil, "rmtree", lambda path, onerror=None: onerror(None, str(path), None))
    stuck = FakeInstaller(tmp_path, make_plan(machine()), answers=["y"])
    assert stuck.uninstall() == 1
    assert any("Could not remove" in line and "venv" in line for line in stuck.lines)


def test_uninstall_removes_only_the_links_that_open_this_copy():
    from installer.main import REMOVE_SHORTCUTS_PS

    assert "GetLink.Path -ne $env:HALCYON_TARGET" in REMOVE_SHORTCUTS_PS


# ------------------------------------------------------------ the launcher, the words, the icon

def test_install_bat_looks_for_the_versions_setup_supports():
    bat = (ROOT / "install.bat").read_text(encoding="utf-8")
    low, high = SUPPORTED
    versions = re.search(r"for %%V in \(([\d. ]+)\)", bat).group(1).split()
    assert versions == [f"3.{m}" for m in range(high[1], low[1] - 1, -1)]
    assert f"{low} <= sys.version_info[:2] <= {high}" in bat
    assert "Python.Python.3.12" in bat and f"3.{high[1]}" == "3.12"


def test_every_message_has_both_languages_with_the_same_blanks():
    fields = string.Formatter()
    for key, (tr, en) in TEXT.items():
        assert tr and en, key
        assert {f for _, f, _, _ in fields.parse(tr) if f} == {f for _, f, _, _ in fields.parse(en) if f}, key


def test_answers_in_either_language():
    assert yes("", True) and not yes("", False)
    assert yes("E", False) and yes("evet", False) and yes("Y", False)
    assert not yes("h", True) and not yes("n", True) and not yes("hayır", True)


def test_the_shortcut_and_the_window_use_the_same_windows_icon():
    from installer.main import ICON
    from ui.app import ICON as WINDOW_ICON

    assert WINDOW_ICON == ROOT / ICON
    data = WINDOW_ICON.read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"
    assert int.from_bytes(data[4:6], "little") >= 4      # several sizes, so it is sharp in every place


def test_the_last_check_says_in_the_log_why_it_failed(tmp_path):
    """The check draws no progress bar, so its lines can go to the log too (review)."""
    import sys

    shown = []
    real = Installer(tmp_path, make_plan(machine()), "en", out=shown.append, log=tmp_path / "install.log")
    code = real.call([sys.executable, "-c", "print('ERROR: Ollama has no mimo-v2.6:9b'); raise SystemExit(1)"],
                     tee=True)
    assert code == 1
    assert shown == ["ERROR: Ollama has no mimo-v2.6:9b"]
    assert "  | ERROR: Ollama has no mimo-v2.6:9b" in (tmp_path / "install.log").read_text(encoding="utf-8")

    fake = FakeInstaller(tmp_path / "fake", make_plan(machine()))
    teed = []
    fake.call = lambda cmd, quiet=False, env=None, tee=False: teed.append(tee) or 0
    fake.check()
    assert teed == [True]


def test_the_shortcuts_carry_the_windows_taskbar_id(tmp_path, monkeypatch):
    """A pinned shortcut is matched to the running window only by the same id (review)."""
    import installer.main as main
    from installer.main import APP_ID, SHORTCUT_PS
    from ui.app import APP_ID as WINDOW_ID

    assert APP_ID == WINDOW_ID
    assert "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3" in SHORTCUT_PS          # System.AppUserModel.ID
    assert "[HalcyonAppId]::Set($path, $env:HALCYON_APP_ID)" in SHORTCUT_PS
    fake = FakeInstaller(tmp_path, make_plan(machine()))
    seen = {}
    fake.call = lambda cmd, quiet=False, env=None, tee=False: seen.update(env or {}) or 0
    monkeypatch.setattr(main.os, "name", "nt")
    fake.make_shortcuts()
    assert seen["HALCYON_APP_ID"] == APP_ID
