"""
Tests for voice/paths.py: the speech engine's files under a folder with Turkish letters in its name.
espeak does not fail there, it ends the program, so the real check runs in a process of its own.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from voice.paths import ascii_folder, short_path

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "Süleyman" / "espeak-ng-data"
    (folder / "lang").mkdir(parents=True)
    (folder / "phontab").write_bytes(b"12345")
    (folder / "lang" / "tr").write_bytes(b"tr")
    return folder


def test_a_plain_path_and_other_systems_are_left_alone(data):
    plain = Path("C:/Users/Asus/espeak-ng-data")
    assert ascii_folder(plain, platform="win32", short=lambda p: pytest.fail("not needed")) == plain
    assert ascii_folder(data, platform="linux") == data


def test_the_short_name_is_used_when_the_disk_keeps_one(data, tmp_path):
    found = ascii_folder(data, platform="win32", short=lambda p: "C:/Users/SLEYMA~1/data", shared=tmp_path / "s")
    assert found == Path("C:/Users/SLEYMA~1/data") and not (tmp_path / "s").exists()


@pytest.mark.parametrize("short", ["", "C:/Süleyman/data"])        # turned off, or no real short name
def test_without_a_short_name_the_files_are_copied_once_and_repaired(data, tmp_path, short):
    shared = tmp_path / "shared"
    find = lambda: ascii_folder(data, platform="win32", short=lambda p: short, shared=shared)  # noqa: E731
    assert find() == shared / "espeak-ng-data"
    assert (shared / "espeak-ng-data" / "lang" / "tr").read_bytes() == b"tr"
    (shared / "espeak-ng-data" / "phontab").write_bytes(b"1")          # a copy that was cut short
    find()
    assert (shared / "espeak-ng-data" / "phontab").read_bytes() == b"12345"


def test_nowhere_to_put_them_is_an_error_not_a_closed_program(data, tmp_path):
    with pytest.raises(OSError, match="speech engine"):
        ascii_folder(data, platform="win32", short=lambda p: "", shared=tmp_path / "paylaşılan")


@pytest.mark.skipif(os.name != "nt" or importlib.util.find_spec("piper") is None, reason="needs Windows and Piper")
def test_piper_finds_its_data_under_a_turkish_user_name(tmp_path):
    home = tmp_path / "Süleyman Kılınç"
    package = Path(importlib.util.find_spec("piper").origin).parent
    shutil.copytree(package, home / "piper")
    if not short_path(home / "piper").isascii() or not short_path(home / "piper"):
        pytest.skip("this disk keeps no short names")
    code = ("import sys; sys.path[:0] = sys.argv[1:3]\n"
            "from voice.paths import ascii_folder\n"
            "from piper.phonemize_espeak import ESPEAK_DATA_DIR, EspeakPhonemizer\n"
            "assert not str(ESPEAK_DATA_DIR).isascii()\n"
            "print(len(EspeakPhonemizer(ascii_folder(ESPEAK_DATA_DIR)).phonemize('tr', 'Merhaba')[0]))")
    result = subprocess.run([sys.executable, "-c", code, str(home), str(ROOT)], capture_output=True, text=True)
    assert result.returncode == 0 and int(result.stdout) > 3, result.stderr


def test_the_detector_is_read_as_bytes_when_its_path_is_not_plain(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    if importlib.util.find_spec("silero_vad") is None:
        pytest.skip("needs silero-vad")
    import types

    import silero_vad
    import torch

    from voice.vad import load_detector

    sound = torch.randn(512, generator=torch.Generator().manual_seed(1)) * 0.3
    with torch.no_grad():
        expected = float(silero_vad.load_silero_vad()(sound, 16000))
    home = tmp_path / "Işıl" / "silero_vad"
    shutil.copytree(Path(silero_vad.__file__).parent, home)
    moved = types.SimpleNamespace(__file__=str(home / "__init__.py"))       # it has no loader to call
    monkeypatch.setitem(sys.modules, "silero_vad", moved)
    with torch.no_grad():
        assert float(load_detector()(sound, 16000)) == pytest.approx(expected)
