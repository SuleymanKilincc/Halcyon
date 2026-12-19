"""
The setup steps, in order. Each step says whether it is already done, so running setup again after a
failure, or to update, skips what is finished. Every command goes through `Installer.call`, which
writes it and its exit code to install.log; the tests replace it with a fake and check the order.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from core.textonly import NotInspectable, from_lines, text_name, text_only_modelfile
from installer.machine import OLLAMA_HOST, find_ollama, ollama_models, read_machine
from installer.plan import InstallPlan, make_plan
from installer.text import text, yes

ROOT = Path(__file__).resolve().parent.parent
SUPPORTED = ((3, 10), (3, 12))       # numpy<2 has no wheels for 3.13; 3.10-3.12 resolve (docs/INSTALL.md)
ICON = Path("ui") / "halcyon.ico"
# The pip a new environment starts with is the one its Python shipped with. Python 3.10's, pip
# 23.0.1, refused a wheel on PyTorch's index on 7 December 2026 ("inconsistent Name":
# typing-extensions against typing_extensions), tried to build it from source and failed, so
# torch never installed. Python 3.12's pip 25.0.1 had worked; an upgraded pip (26.3) resolved it.
PIP_MIN = 25


def torch_minimum(root: Path) -> tuple[int, ...]:
    """The lowest torch requirements.txt accepts (`torch>=2.4.0` -> (2, 4, 0)); (0,) if it names none."""
    try:
        lines = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return (0,)
    for line in lines:
        line = line.split("#")[0].strip().replace(" ", "")
        if line.startswith("torch>="):
            try:
                return tuple(int(x) for x in line[len("torch>="):].split(",")[0].split("."))
            except ValueError:
                return (0,)
    return (0,)

# The window's taskbar identity (ui/app.py sets it on the running process). Windows matches a
# pinned shortcut to the running window by this id only when the shortcut carries it too (review),
# and WScript.Shell cannot write it, so the property store is written through shell32.
APP_ID = "Halcyon.Halcyon"
SHORTCUT_PS = r"""
$appId = @'
using System;
using System.Runtime.InteropServices;
public static class HalcyonAppId {
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    public struct PropertyKey { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit, Size = 16)]
    public struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int GetAt(uint index, out PropertyKey key);
        [PreserveSig] int GetValue(ref PropertyKey key, out PropVariant value);
        [PreserveSig] int SetValue(ref PropertyKey key, ref PropVariant value);
        [PreserveSig] int Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bindContext, int flags,
        ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    public static void Set(string path, string id) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore store;
        SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out store);   // GPS_READWRITE
        PropertyKey key = new PropertyKey();
        key.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");                 // System.AppUserModel.ID
        key.pid = 5;
        PropVariant value = new PropVariant();
        value.vt = 31;                                                                  // VT_LPWSTR
        value.p = Marshal.StringToCoTaskMemUni(id);
        try {
            Marshal.ThrowExceptionForHR(store.SetValue(ref key, ref value));
            Marshal.ThrowExceptionForHR(store.Commit());
        } finally {
            Marshal.FreeCoTaskMem(value.p);
            Marshal.ReleaseComObject(store);
        }
    }
}
'@
$withId = $true
try { Add-Type -TypeDefinition $appId -ErrorAction Stop } catch { $withId = $false }
$ws = New-Object -ComObject WScript.Shell
$shell = New-Object -ComObject Shell.Application
$places = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))
if ($env:HALCYON_PLACES) { $places = @($env:HALCYON_PLACES) }      # the tests' own folder
foreach ($dir in $places) {
    $path = Join-Path $dir 'Halcyon.lnk'
    # WScript.Shell writes paths in the system's code page: on an English Windows the links of a
    # user called Işıl opened nothing (measured with a letter outside this one's). So it only
    # makes the file, and Shell.Application, which keeps every letter, fills it in.
    $ws.CreateShortcut($path).Save()
    $link = $shell.NameSpace($dir).ParseName('Halcyon.lnk').GetLink
    $link.Path = $env:HALCYON_TARGET
    $link.Arguments = '-m ui'
    $link.WorkingDirectory = $env:HALCYON_DIR
    $link.SetIconLocation($env:HALCYON_ICON, 0)
    $link.Description = 'Halcyon'
    $link.Save($path)
    # Without the id the shortcut still opens Halcyon; a pinned one may then show a second icon.
    if ($withId) {
        try { [HalcyonAppId]::Set($path, $env:HALCYON_APP_ID) }
        catch { Write-Warning "Halcyon.lnk: taskbar id not set ($($_.Exception.Message))" }
    }
}
"""
# Only the links that open this copy's environment: another copy of Halcyon may have made its own.
REMOVE_SHORTCUTS_PS = r"""
$shell = New-Object -ComObject Shell.Application
$failed = 0
$places = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))
if ($env:HALCYON_PLACES) { $places = @($env:HALCYON_PLACES) }
foreach ($dir in $places) {
    $path = Join-Path $dir 'Halcyon.lnk'
    if (-not (Test-Path -LiteralPath $path)) { continue }
    if ($shell.NameSpace($dir).ParseName('Halcyon.lnk').GetLink.Path -ne $env:HALCYON_TARGET) { continue }
    try { Remove-Item -LiteralPath $path -ErrorAction Stop } catch { $failed = 1 }
}
exit $failed
"""


def venv_python(root: Path, windowed: bool = False) -> Path:
    if os.name == "nt":
        return root / "venv" / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return root / "venv" / "bin" / "python"


class StepFailed(RuntimeError):
    pass


class Installer:
    winget_flags: tuple[str, ...] = ()

    def __init__(self, root: Path, plan: InstallPlan, lang: str, *, assume_yes: bool = False,
                 ask=input, out=print, log: Path | None = None) -> None:
        self.root, self.plan, self.lang = root, plan, lang
        self.assume_yes, self._ask, self._out = assume_yes, ask, out
        self.log_path = log or root / "install.log"
        self.python = venv_python(root)

    # ------------------------------------------------------------ plumbing (replaced in tests)

    def log(self, line: str) -> None:
        with open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")

    def call(self, cmd: list[str], *, quiet: bool = False, env: dict | None = None, tee: bool = False) -> int:
        """
        Run a command in the setup folder. Its output goes to the console, where pip and ollama draw
        progress bars; a pipe would turn those off. With `tee` (a command that draws none, like the
        last check) each line also goes to install.log, so the log says why it failed (review).
        """
        self.log("$ " + subprocess.list2cmdline([str(c) for c in cmd]))
        try:
            if tee:
                return self._tee([str(c) for c in cmd], env)
            sink = subprocess.DEVNULL if quiet else None
            code = subprocess.call([str(c) for c in cmd], cwd=self.root, stdout=sink, stderr=sink,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
        except OSError as exc:
            self.log(f"  could not start: {exc}")
            return 127
        self.log(f"  exit {code}")
        return code

    def _tee(self, cmd: list[str], env: dict | None) -> int:
        with subprocess.Popen(cmd, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})}) as process:
            for line in process.stdout:
                line = line.rstrip("\r\n")
                self._out(line)
                self.log("  | " + line)
        self.log(f"  exit {process.returncode}")
        return process.returncode

    def output(self, cmd: list[str]) -> str:
        self.log("$ " + subprocess.list2cmdline([str(c) for c in cmd]))
        # UTF-8: `ollama show --modelfile` prints the model's license, which the console code page
        # cannot always decode.
        result = subprocess.run([str(c) for c in cmd], cwd=self.root, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        self.log(f"  exit {result.returncode}")
        return result.stdout.strip() if result.returncode == 0 else ""

    def start(self, cmd: list[str]) -> None:
        """Start a program that outlives setup (the Ollama server, the window)."""
        self.log("& " + subprocess.list2cmdline([str(c) for c in cmd]))
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        subprocess.Popen([str(c) for c in cmd], cwd=self.root, creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def find_ollama(self) -> str | None:
        return find_ollama()

    def has_winget(self) -> bool:
        return shutil.which("winget") is not None

    def ollama_models(self) -> frozenset[str] | None:
        return ollama_models()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    # ------------------------------------------------------------ talking

    def say(self, key: str, **values) -> None:
        self._out(text(self.lang, key, **values))

    # What the window of HalcyonSetup.exe shows instead (installer/events.py).
    def on_steps(self, titles: list[str]) -> None:
        pass

    def on_step(self, n: int, state: str) -> None:
        pass

    def offer_to_open(self) -> None:
        if self.confirm("ask.launch"):
            self.start([venv_python(self.root, windowed=True), "-m", "ui"])

    def confirm(self, key: str, default: bool = True) -> bool:
        if self.assume_yes:
            return True
        try:
            return yes(self._ask(text(self.lang, key)), default)
        except EOFError:
            return False

    def must(self, code: int) -> None:
        if code != 0:
            raise StepFailed(code)

    def works(self, *cmd: str) -> bool:
        return self.call(list(cmd), quiet=True) == 0

    # ------------------------------------------------------------ steps

    def steps(self) -> list[tuple[str, str, callable, callable]]:
        kind = text(self.lang, "kind.cuda" if self.plan.cuda else "kind.cpu")
        return [
            ("venv", text(self.lang, "step.venv"), self.venv_done, self.make_venv),
            ("pip", text(self.lang, "step.pip"), self.pip_done, self.upgrade_pip),
            ("torch", text(self.lang, "step.torch", kind=kind), self.torch_done, self.install_torch),
            ("packages", text(self.lang, "step.packages"), lambda: False, self.install_packages),
            ("ollama", text(self.lang, "step.ollama"), lambda: False, self.prepare_ollama),
            ("model", text(self.lang, "step.model", name=self.plan.llm_model), self.model_done, self.pull_model),
            ("textonly", text(self.lang, "step.textonly"), self.text_only_done, self.make_text_only),
            ("speech", text(self.lang, "step.speech"), self.speech_done, self.fetch_speech),
            ("shortcut", text(self.lang, "step.shortcut"), lambda: False, self.make_shortcuts),
            ("check", text(self.lang, "step.check"), lambda: False, self.check),
        ]

    def venv_done(self) -> bool:
        low, high = SUPPORTED
        return self.python.is_file() and self.works(
            str(self.python), "-c", f"import sys; sys.exit(not {low} <= sys.version_info[:2] <= {high})")

    def make_venv(self) -> None:
        # --clear: a venv that exists but fails the check (moved folder, other Python) is rebuilt.
        self.must(self.call([sys.executable, "-m", "venv", "--clear", "venv"]))

    def pip_done(self) -> bool:
        return self.works(str(self.python), "-c",
                          f"import sys, pip; sys.exit(int(pip.__version__.split('.')[0]) < {PIP_MIN})")

    def upgrade_pip(self) -> None:
        self.must(self.call([self.python, "-m", "pip", "install", "--upgrade", "pip"]))

    def torch_done(self) -> bool:
        # The right kind (CUDA or not) and new enough for requirements.txt: an older torch would be
        # pinned by install_packages and then conflict with requirements.txt on every run (review).
        low = torch_minimum(self.root)
        return self.works(str(self.python), "-c",
                          "import sys, torch; "
                          "v = tuple(int(x) for x in torch.__version__.split('+')[0].split('.')[:3]); "
                          f"sys.exit((torch.version.cuda is not None) != {self.plan.cuda} or v < {low})")

    def install_torch(self) -> None:
        # Only from PyTorch's own index: with it as an extra index, pip prefers PyPI's newer
        # CPU-only torch (2.15.0 over 2.14.1+cu126, resolved 1 December 2026).
        replace = ["--force-reinstall", "--no-deps"] if self.works(str(self.python), "-c", "import torch") else []
        self.must(self.call([self.python, "-m", "pip", "install", "torch", "--index-url",
                             self.plan.torch_index, *replace]))

    def install_packages(self) -> None:
        # The torch just installed is pinned, so nothing in requirements.txt can swap it for PyPI's CPU build.
        version = self.output([self.python, "-c", "import torch; print(torch.__version__)"])
        if not version:
            raise StepFailed("torch")
        pins = self.root / "venv" / "halcyon-constraints.txt"
        pins.parent.mkdir(parents=True, exist_ok=True)
        pins.write_text(f"torch=={version}\n", encoding="utf-8")
        self.must(self.call([self.python, "-m", "pip", "install", "-r", "requirements.txt", "-c", pins]))
        # Without its requirements: faster-whisper would bring PyAV, which Halcyon never uses and
        # whose wheel carries GPL codecs (requirements-no-deps.txt).
        self.must(self.call([self.python, "-m", "pip", "install", "--no-deps", "-r", "requirements-no-deps.txt",
                             "-c", pins]))

    def prepare_ollama(self) -> None:
        ollama = self.find_ollama()
        if ollama is None:
            if not self.has_winget() or not self.confirm("ask.ollama"):
                self.say("note.no_winget")
                raise StepFailed("ollama")
            self.must(self.call(["winget", "install", "-e", "--id", "Ollama.Ollama", *self.winget_flags]))
            ollama = self.find_ollama()
            if ollama is None:
                raise StepFailed("ollama")
        if self.ollama_models() is not None:
            return
        self.say("ollama_wait")
        self.start([ollama, "serve"])
        for _ in range(60):
            self.sleep(0.5)
            if self.ollama_models() is not None:
                return
        raise StepFailed("ollama serve")

    def model_done(self) -> bool:
        return self.plan.llm_model in (self.ollama_models() or ())

    def pull_model(self) -> None:
        self.must(self.call([self.find_ollama() or "ollama", "pull", self.plan.llm_model]))

    def _text_only(self) -> str | None:
        """
        The text-only Modelfile for the plan's model, None when it has no projector. Raises
        NotInspectable when Ollama would not show the model or a file of it could not be read.
        """
        ollama = self.find_ollama() or "ollama"
        shown = self.output([ollama, "show", self.plan.llm_model, "--modelfile"])
        if not shown:
            raise NotInspectable(f"ollama show {self.plan.llm_model} failed")
        return text_only_modelfile(shown)

    def text_only_done(self) -> bool:
        """
        The copy is there and made from the model's current files. After `ollama pull` brings
        newer weights the old copy would keep the old ones, so it is made again (review).
        """
        copy = text_name(self.plan.llm_model)
        if copy not in (self.ollama_models() or ()):
            return False
        try:
            wanted = self._text_only()
        except NotInspectable:
            return False                 # make_text_only says what went wrong
        shown = self.output([self.find_ollama() or "ollama", "show", copy, "--modelfile"])
        return wanted is not None and from_lines(shown) == from_lines(wanted)

    def make_text_only(self) -> None:
        """
        A copy of the model without its vision projector, which Halcyon never uses and which
        pushed part of the 9B off the card (core/textonly.py). Made from the same files: no
        download, almost no disk. The window uses it when it exists.

        Not being able to look is not the same as there being nothing to do: then setup says
        so and goes on, since the window still works with the model itself, only slower.
        """
        ollama = self.find_ollama() or "ollama"
        try:
            modelfile = self._text_only()
        except NotInspectable as error:
            self.log(f"  could not inspect the model: {error}")
            self.say("textonly_skipped", model=self.plan.llm_model, why=error)
            return
        if modelfile is None:
            self.log("  no vision projector: no copy needed")
            return
        path = self.root / "venv" / "halcyon-text.Modelfile"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(modelfile, encoding="utf-8")
        self.must(self.call([ollama, "create", text_name(self.plan.llm_model), "-f", path]))

    def speech_done(self) -> bool:
        return self.works(str(self.python), "-m", "installer.speech", *self.plan.whisper, "--check")

    def fetch_speech(self) -> None:
        self.must(self.call([self.python, "-m", "installer.speech", *self.plan.whisper]))

    def make_shortcuts(self) -> None:
        if os.name != "nt":
            return
        self.must(self.call(["powershell", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT_PS], env={
            "HALCYON_TARGET": str(venv_python(self.root, windowed=True)),
            "HALCYON_DIR": str(self.root),
            "HALCYON_APP_ID": APP_ID,
            "HALCYON_ICON": str(self.root / ICON),
        }))

    def check(self) -> None:
        """What the window will run, and that PyTorch can use the card it was installed for."""
        cuda = ["--cuda"] if self.plan.cuda else []
        self.must(self.call([self.python, "-m", "installer.check", *cuda, self.plan.llm_model], tee=True))

    # ------------------------------------------------------------ the whole run

    def run(self) -> int:
        steps = self.steps()
        self.on_steps([title for _, title, _, _ in steps])
        for n, (key, title, done, do) in enumerate(steps, 1):
            self._out("")
            self.say("step", n=n, of=len(steps), what=title)
            self.log(f"step {key}")
            self.on_step(n, "run")
            try:
                if done():
                    self.say("already")
                    self.on_step(n, "skip")
                    continue
                do()
                self.on_step(n, "done")
            except StepFailed as exc:
                self.log(f"step {key} failed: {exc}")
                self.on_step(n, "failed")
                self.say("failed", log=self.log_path)
                return 1
            except Exception:  # noqa: BLE001 - a bug here must still end in a readable message
                self.log(traceback.format_exc())
                self.on_step(n, "failed")
                self.say("failed", log=self.log_path)
                return 1
        self._out("")
        self.say("done")
        self.offer_to_open()
        return 0

    def uninstall(self) -> int:
        if not self.confirm("ask.remove", default=False):
            self.say("cancelled")
            return 1
        left = []
        if os.name == "nt" and self.call(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                          REMOVE_SHORTCUTS_PS],
                                         env={"HALCYON_TARGET": str(venv_python(self.root, windowed=True))}):
            left.append("Halcyon.lnk")
        venv = self.root / "venv"
        problems = []
        shutil.rmtree(venv, onerror=lambda func, path, exc: problems.append(path))
        if venv.exists():
            self.log(f"  could not remove: {problems[:5]}")
            left.append(str(venv))
        if left:
            # A running Halcyon holds its environment's files (review: this was reported as removed).
            self.say("remove_failed", what=", ".join(left))
            return 1
        chats = Path(os.environ.get("LOCALAPPDATA", "~")) / "Halcyon"
        self.say("removed", chats=chats, model=self.plan.llm_model)
        return 0


def plan_rows(lang: str, plan: InstallPlan) -> list[tuple[str, float]]:
    """Each download as people read it, with its size in GB."""
    rows = []
    for item in plan.downloads:
        if item.what in ("packages", "ollama", "voices"):
            label = text(lang, f"item.{item.what}")
        elif item.what.startswith("whisper-"):
            label = text(lang, "item.whisper", name=item.what[len("whisper-"):])
        else:
            label = text(lang, "item.llm", name=item.what)
        rows.append((label, item.gb))
    return rows


def show_plan(installer: Installer, plan: InstallPlan, machine) -> None:
    say = installer.say
    gpu = machine.gpu
    if gpu:
        say("gpu", name=gpu.name, total=gpu.total_gib, free=gpu.free_gib)   # GiB, as the window reports it
    else:
        say("no_gpu")
    say("choice", profile=plan.profile, llm=plan.llm_model, stt=plan.stt_model)
    installer._out("")
    say("downloads")
    for label, gb in plan_rows(installer.lang, plan):
        installer._out(f"  {gb:5.2f} GB  {label}")
    say("total", gb=plan.download_gb, disk=plan.disk_gb, free=machine.free_disk_gb)
    for note in plan.notes:
        values = {"driver": ".".join(map(str, gpu.driver))} if note == "driver" else {}
        say(f"note.{note}", **values)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m installer", description="Set up Halcyon on this computer.")
    parser.add_argument("--yes", action="store_true", help="answer yes to every question")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="show what would be installed, change nothing")
    mode.add_argument("--uninstall", action="store_true", help="remove the Python environment and the shortcuts")
    parser.add_argument("--events", action="store_true", help=argparse.SUPPRESS)   # for HalcyonSetup.exe
    parser.add_argument("--lang", choices=("tr", "en"), help="the language of the messages")
    args = parser.parse_args(argv)

    from ui.app import system_language

    lang = args.lang or system_language()
    # The window talks to Ollama at localhost:11434 (config.py). The server setup starts, and every
    # ollama command it runs, inherit this, so they all use that one server (review: an
    # OLLAMA_HOST set to another port made setup probe one server and pull into another).
    os.environ["OLLAMA_HOST"] = OLLAMA_HOST
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")   # Turkish letters in a cp1252/cp857 console
    if not args.events:
        print(text(lang, "title"))
        print()
    low, high = SUPPORTED
    if not low <= sys.version_info[:2] <= high:
        print(text(lang, "python_bad", version=".".join(map(str, sys.version_info[:3]))))
        return 2

    machine = read_machine(ROOT)
    plan = make_plan(machine)
    if args.events:
        from installer.events import EventInstaller, send, send_plan

        if args.plan or "disk" in plan.notes or "no_winget" in plan.notes:
            send_plan(lang, plan, machine)
            return 0 if args.plan else 1
        installer = EventInstaller(ROOT, plan, lang)
        installer.log(f"plan {plan}")
        code = installer.run()
        send("end", code=code)
        return code
    installer = Installer(ROOT, plan, lang, assume_yes=args.yes)
    if args.uninstall:
        return installer.uninstall()
    show_plan(installer, plan, machine)
    print()
    if args.plan:
        return 0
    if "disk" in plan.notes or ("no_winget" in plan.notes):
        return 1
    if not installer.confirm("ask.go"):
        installer.say("cancelled")
        return 1
    installer.log(f"plan {plan}")
    return installer.run()
