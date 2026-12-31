"""
Setup for the window of HalcyonSetup.exe: the same steps as in a console (installer/main.py), told as
one JSON object per line on the standard output, which packaging/Setup.cs draws.

    python -m installer --events --plan      one "plan"
    python -m installer --events             "steps", then "step", "progress" and "line", then "end"

It asks nothing: the window shows the plan and has the yes before it starts this.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from installer.machine import OLLAMA_URL, WHISPER_REPOS, hub_cache
from installer.main import Installer, StepFailed, plan_rows
from installer.plan import WHISPER_DOWNLOAD_GB
from installer.text import text

ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)")
PIP_PROGRESS = re.compile(r"Progress (\d+) of (\d+)$")          # pip --progress-bar raw
DRAWN = re.compile(r"[\s\-\\|/.█▒░▏▎▍▌▋▊▉]*$")                   # a spinner or a bar, with no words


def send(kind: str, **values) -> None:
    # ASCII only, so no console code page can change a letter.
    sys.stdout.write(json.dumps({"type": kind, **values}) + "\n")
    sys.stdout.flush()


def pieces(stream):
    """What a program writes, cut where it ends a line or draws over one (a bare carriage return)."""
    line = b""
    while True:
        chunk = stream.read1(4096)
        if not chunk:
            break
        *whole, line = re.split(rb"[\r\n]+", line + chunk)
        yield from whole
    yield line


def size_of(folders: list[Path]) -> int:
    """Bytes in these folders now; links are not followed, so a file is not counted twice."""
    total = 0
    for folder in folders:
        for root, _, names in os.walk(folder):
            for name in names:
                try:
                    total += os.lstat(os.path.join(root, name)).st_size
                except OSError:
                    pass                     # renamed while we looked
    return total


class EventInstaller(Installer):
    winget_flags = ("--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity")

    def __init__(self, root: Path, plan, lang: str, *, emit=send, **kwargs) -> None:
        super().__init__(root, plan, lang, assume_yes=True, out=self._line, **kwargs)
        self.emit = emit

    def _line(self, line: str) -> None:
        if line.strip():
            self.emit("line", text=line.strip())

    def on_steps(self, titles: list[str]) -> None:
        self.emit("steps", titles=titles)

    def on_step(self, n: int, state: str) -> None:
        self.emit("step", n=n, state=state)

    def offer_to_open(self) -> None:
        """The window's last page does."""

    def call(self, cmd: list, *, quiet: bool = False, env: dict | None = None, tee: bool = False) -> int:
        if quiet:
            return super().call(cmd, quiet=True, env=env)
        cmd = [str(c) for c in cmd]
        self.log("$ " + subprocess.list2cmdline(cmd))
        settings = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **(env or {})}
        if "pip" in cmd and "--upgrade" not in cmd:      # the pip being upgraded may not know "raw"
            settings["PIP_PROGRESS_BAR"] = "raw"
        try:
            process = subprocess.Popen(cmd, cwd=self.root, env=settings, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError as exc:
            self.log(f"  could not start: {exc}")
            return 127
        with process:
            for raw in pieces(process.stdout):
                self._told(ANSI.sub("", raw.decode("utf-8", "replace")).strip())
        self.log(f"  exit {process.returncode}")
        return process.returncode

    def _told(self, line: str) -> None:
        bar = PIP_PROGRESS.match(line)
        if bar:
            self.emit("progress", done=int(bar[1]), total=int(bar[2]))
        elif not DRAWN.match(line):
            if line.startswith(("Installing collected", "Downloading", "Using cached")):
                self.emit("progress", done=0, total=0)       # a new file, or no size to show
            # Unlike in a console, nothing scrolls by to be read later, so the log keeps it all.
            self.log("  | " + line)
            self._line(line)

    def pull_model(self) -> None:
        """Through Ollama's own API: the command draws its progress for a console."""
        request = urllib.request.Request(f"{OLLAMA_URL}/api/pull", method="POST",
                                         data=json.dumps({"model": self.plan.llm_model}).encode(),
                                         headers={"Content-Type": "application/json"})
        self.log(f"$ POST /api/pull {self.plan.llm_model}")
        layers: dict[str, tuple[int, int]] = {}
        said = ""
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                for raw in response:
                    event = json.loads(raw)
                    if event.get("error"):
                        raise StepFailed(event["error"])
                    if event.get("total"):
                        layers[event.get("digest", "")] = (event.get("completed", 0), event["total"])
                        self.emit("progress", done=sum(d for d, _ in layers.values()),
                                  total=sum(t for _, t in layers.values()))
                    elif event.get("status") != said:
                        self.emit("progress", done=0, total=0)
                    if event.get("status") and event["status"] != said:
                        said = event["status"]
                        self.log("  | " + said)
                        self._line(said)
        except (OSError, ValueError) as exc:
            raise StepFailed(f"pull: {exc}") from exc
        if said != "success":
            raise StepFailed(f"pull ended with: {said or 'nothing'}")

    def fetch_speech(self) -> None:
        """Its library shows no progress, so the files are watched as they grow."""
        folders = [hub_cache() / ("models--" + WHISPER_REPOS[name].replace("/", "--")) for name in self.plan.whisper]
        folders.append(self.root / "models" / "supertonic-3")
        total = int(sum(d.gb for d in self.plan.downloads
                        if d.what == "voices" or d.what[len("whisper-"):] in WHISPER_DOWNLOAD_GB) * 1e9)
        before, over = size_of(folders), threading.Event()

        def watch() -> None:
            while not over.wait(1.0):
                self.emit("progress", done=min(size_of(folders) - before, total), total=total)

        watcher = threading.Thread(target=watch, daemon=True)
        if total:
            watcher.start()
        try:
            super().fetch_speech()
        finally:
            over.set()
            if total:
                watcher.join()


def send_plan(lang: str, plan, machine) -> None:
    gpu = machine.gpu
    rows = [[label, f"{gb:.2f} GB"] for label, gb in plan_rows(lang, plan)]
    gb = plan.download_gb
    if machine.packages:          # an update: pip fetches only what changed, and nobody can say how much
        rows[0][1] = text(lang, "if_needed")
        gb = round(gb - plan.downloads[0].gb, 2)
    notes = [text(lang, f"note.{note}", **({"driver": ".".join(map(str, gpu.driver))} if note == "driver" else {}))
             for note in plan.notes]
    send("plan",
         machine=text(lang, "gpu", name=gpu.name, total=gpu.total_gib, free=gpu.free_gib) if gpu else text(lang, "no_gpu"),
         model=plan.llm_model, downloads=rows,
         total=text(lang, "total", gb=gb, disk=plan.disk_gb, free=machine.free_disk_gb),
         notes=notes, ok=not {"disk", "no_winget"} & set(plan.notes))
