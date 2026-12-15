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
    for name in ("venv/pyvenv.cfg", "models/piper/tr.onnx", "install.log", "core/__pycache__/llm.pyc",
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
