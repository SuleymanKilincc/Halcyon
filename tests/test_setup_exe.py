"""
Tests for HalcyonSetup.exe (packaging/Setup.cs, scripts/build_setup.py). The program is built here with
the compiler that is part of Windows and run for real, always with --quiet and a folder of the
test's own, so no shortcut, registry entry or installed Halcyon is touched.
"""

import ast
import hashlib
import io
import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from scripts import build_setup

ROOT = Path(__file__).resolve().parent.parent
windows = pytest.mark.skipif(build_setup.compiler() is None, reason="built and run on Windows")
LIST = "halcyon-files.txt"


# ------------------------------------------------------------------ the package

def test_nothing_halcyon_runs_imports_what_is_left_out():
    left_out = {"bench", "scripts", "tests", "packaging"}
    for name in build_setup.shipped_files():
        if name.endswith(".py"):
            for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
                modules = ([a.name for a in node.names] if isinstance(node, ast.Import)
                           else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
                assert not left_out & {m.split(".")[0] for m in modules}, name


def test_the_package_has_what_setup_needs_and_is_the_same_every_time():
    data = build_setup.package()
    assert data == build_setup.package()
    archive = zipfile.ZipFile(io.BytesIO(data))
    names = set(archive.namelist())
    assert {"install.bat", "requirements.txt", "LICENSE", "ui/web/index.html", "ui/halcyon.ico",
            "installer/main.py", "workspace/.gitkeep"} <= names
    assert not [n for n in names if n.startswith(("tests/", ".github/", ".claude/", "venv/", "models/"))]
    bat = archive.read("install.bat")
    assert bat.count(b"\r\n") == bat.count(b"\n") > 0


def test_a_tag_that_is_not_the_windows_version_is_refused(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["build_setup", "--tag", "v9.9.9"])
    assert build_setup.main() == 1 and "v9.9.9" in capsys.readouterr().err


# ------------------------------------------------------------------ the program

@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    built = build_setup.build(tmp_path_factory.mktemp("dist"))
    digest = built.with_name("HalcyonSetup.exe.sha256").read_text().split()
    assert b"\r" not in built.with_name("HalcyonSetup.exe.sha256").read_bytes()      # sha256sum -c on Linux
    assert digest == [hashlib.sha256(built.read_bytes()).hexdigest(), "HalcyonSetup.exe"]
    return built


def run(exe, folder, *options):
    result = subprocess.run([str(exe), "--quiet", "--lang", "en", "--dir", str(folder), *options],
                            capture_output=True, timeout=60)
    return result.returncode, result.stdout.decode("utf-8")


def contents(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def installed(exe, tmp_path):
    folder = tmp_path / "Süleyman Kılınç" / "Halcyon"
    assert run(exe, folder, "--files-only")[0] == 0
    return folder


@windows
def test_a_first_install_puts_every_file_in_its_place(exe, installed):
    files = set(build_setup.shipped_files()) | {"HalcyonSetup.exe"}
    assert contents(installed) == files | {LIST}
    assert set((installed / LIST).read_text(encoding="utf-8").split("\n")) - {""} == files
    assert (installed / "core" / "llm.py").read_bytes() == (ROOT / "core" / "llm.py").read_bytes()


@windows
def test_a_folder_with_something_else_in_it_is_left_alone(exe, tmp_path):
    (tmp_path / "tez.docx").write_text("mine")
    code, said = run(exe, tmp_path, "--files-only")
    assert code == 1 and "not empty" in said and contents(tmp_path) == {"tez.docx"}
    code, said = run(exe, tmp_path, "--uninstall")
    assert code == 1 and "not installed" in said and contents(tmp_path) == {"tez.docx"}


@windows
def test_a_first_install_that_was_cut_short_can_be_run_again(exe, tmp_path):
    (tmp_path / ".halcyon-new" / "core").mkdir(parents=True)
    (tmp_path / ".halcyon-new" / "core" / "llm.py").write_text("half")
    assert run(exe, tmp_path, "--files-only")[0] == 0
    assert not (tmp_path / ".halcyon-new").exists() and (tmp_path / "install.bat").is_file()


@windows
def test_an_update_replaces_its_own_files_and_keeps_everything_else(exe, installed):
    (installed / "core" / "llm.py").write_text("old version")
    (installed / "core" / "gone.py").write_text("no longer part of Halcyon")
    with open(installed / LIST, "a", encoding="utf-8") as listed:
        listed.write("core/gone.py\n")
    for mine in ("workspace/notlarım.txt", "venv/pyvenv.cfg", "models/piper/tr.onnx"):
        (installed / mine).parent.mkdir(parents=True, exist_ok=True)
        (installed / mine).write_text("keep")
    assert run(exe, installed, "--files-only")[0] == 0
    assert (installed / "core" / "llm.py").read_bytes() == (ROOT / "core" / "llm.py").read_bytes()
    assert not (installed / "core" / "gone.py").exists()
    assert all((installed / mine).read_text() == "keep"
               for mine in ("workspace/notlarım.txt", "venv/pyvenv.cfg", "models/piper/tr.onnx"))


def fill(folder):
    """What setup and Halcyon leave in the folder while they work, a path over 260 characters included."""
    deep = folder / "venv" / "Lib" / Path(*["a" * 60] * 4)
    os.makedirs("\\\\?\\" + str(deep))
    with open("\\\\?\\" + str(deep / ("b" * 60)), "w") as handle:
        handle.write("x")
    for name in ("venv/pyvenv.cfg", "models/piper/tr.onnx", "models/supertonic-3/onnx/v.onnx", "install.log", "core/__pycache__/llm.pyc",
                 "__pycache__/config.pyc"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x")
    (folder / "venv" / "pyvenv.cfg").chmod(0o444)


@windows
def test_uninstalling_leaves_nothing_behind(exe, installed):
    fill(installed)
    code, said = run(exe, installed, "--uninstall")
    assert code == 0 and "chats are kept" in said and not installed.exists()


@windows
def test_uninstalling_keeps_the_users_own_files_and_says_where(exe, installed):
    fill(installed)
    (installed / "workspace" / "tez.txt").write_text("mine")
    code, said = run(exe, installed, "--uninstall")
    assert code == 0 and str(installed) in said and contents(installed) == {"workspace/tez.txt"}


@windows
def test_the_copy_settings_starts_removes_itself_too(installed):
    assert run(installed / "HalcyonSetup.exe", installed, "--uninstall")[0] == 0
    deadline = time.time() + 30
    while installed.exists() and time.time() < deadline:
        time.sleep(0.2)
    assert not installed.exists()


@windows
def test_a_list_that_points_outside_the_folder_removes_nothing(exe, installed):
    outside = installed.parent / "başka.txt"
    outside.write_text("mine")
    with open(installed / LIST, "a", encoding="utf-8") as listed:
        listed.write("../başka.txt\n")
    before = contents(installed)
    code, said = run(exe, installed, "--uninstall")
    assert code == 1 and "Not a valid file name" in said
    assert outside.exists() and contents(installed) == before


@windows
def test_an_open_halcyon_is_neither_updated_nor_removed(exe, installed):
    python = installed / "venv" / "Scripts" / "pythonw.exe"
    python.parent.mkdir(parents=True)
    shutil.copy(Path(os.environ["WINDIR"]) / "System32" / "ping.exe", python)      # any program that keeps running
    with subprocess.Popen([str(python), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL) as running:
        try:
            before = contents(installed)
            for option in ("--files-only", "--uninstall"):
                code, said = run(exe, installed, option)
                assert code == 1 and "is open" in said
            assert contents(installed) == before
        finally:
            running.kill()


@windows
def test_a_link_into_another_folder_is_removed_without_touching_that_folder(exe, installed, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "tez.txt").write_text("mine")
    (other / "tez.txt").chmod(0o444)
    (installed / "venv").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(installed / "venv" / "link"), str(other)], check=True,
                   capture_output=True)
    assert run(exe, installed, "--uninstall")[0] == 0 and not installed.exists()
    assert (other / "tez.txt").read_text() == "mine" and not os.access(other / "tez.txt", os.W_OK)


@windows
def test_the_window_removes_halcyon_without_a_question_when_told_to(exe, installed, tmp_path):
    """The window itself: --passive presses its button, and it draws every page it shows."""
    shots = tmp_path / "shots"
    shots.mkdir()
    result = subprocess.run([str(exe), "--passive", "--lang", "tr", "--uninstall", "--dir", str(installed)],
                            env={**os.environ, "HALCYON_SETUP_SHOTS": str(shots), "HALCYON_PLACES": str(tmp_path)}, timeout=60)
    assert result.returncode == 0 and not installed.exists()


@windows
def test_the_window_says_why_a_folder_is_refused(exe, tmp_path):
    (tmp_path / "tez.docx").write_text("mine")
    result = subprocess.run([str(exe), "--passive", "--lang", "en", "--dir", str(tmp_path)], capture_output=True, timeout=60)
    assert result.returncode == 1 and "not empty" in result.stdout.decode("utf-8")
    assert contents(tmp_path) == {"tez.docx"}


@windows
def test_the_root_of_a_disk_is_refused(exe):
    code, said = run(exe, Path("C:/"), "--files-only")
    assert code == 1 and "root of a disk" in said


@windows
def test_shortcuts_keep_letters_outside_the_systems_code_page(exe, tmp_path, monkeypatch):
    """No code page has all of these letters, so some Windows lost them wherever this runs."""
    from installer.main import REMOVE_SHORTCUTS_PS, SHORTCUT_PS

    folder, places = tmp_path / "Işıl Łucja Ωμέγα" / "Halcyon", tmp_path / "places"
    places.mkdir()
    monkeypatch.setenv("HALCYON_PLACES", str(places))
    assert run(exe, folder, "--files-only")[0] == 0
    target = folder / "venv" / "Scripts" / "pythonw.exe"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"")
    made = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT_PS],
                          env={**os.environ, "HALCYON_TARGET": str(target), "HALCYON_DIR": str(folder),
                               "HALCYON_ICON": str(folder / "ui" / "halcyon.ico"), "HALCYON_APP_ID": "Halcyon.Test"},
                          capture_output=True, text=True, errors="replace")
    link = places / "Halcyon.lnk"
    assert made.returncode == 0 and link.is_file(), made.stderr
    data = link.read_bytes()
    assert str(folder).encode("utf-16-le") in data and "-m ui".encode("utf-16-le") in data
    assert "Halcyon.Test".encode("utf-16-le") in data                  # the taskbar id is still set
    # Another copy's uninstall leaves it alone; its own removes it.
    elsewhere = tmp_path / "other copy"
    assert run(exe, elsewhere, "--files-only")[0] == 0 and run(exe, elsewhere, "--uninstall")[0] == 0
    assert link.is_file()
    remove = ["powershell", "-NoProfile", "-NonInteractive", "-Command", REMOVE_SHORTCUTS_PS]
    subprocess.run(remove, env={**os.environ, "HALCYON_TARGET": str(elsewhere / "pythonw.exe")}, check=True)
    assert link.is_file()
    kept = link.read_bytes()
    subprocess.run(remove, env={**os.environ, "HALCYON_TARGET": str(target)}, check=True)     # install.bat --uninstall
    assert not link.exists()
    link.write_bytes(kept)
    assert run(exe, folder, "--uninstall")[0] == 0 and not link.exists()
