"""
Which new models are worth a trial on this project's card?

    python -m bench.new_models               # the last 8 days, for 8 GB of graphics memory
    python -m bench.new_models --days 30 --markdown

New local models come out every week, and most of them cannot run here or cannot call tools. This
reads Ollama's public list of the newest ones and keeps those that

* can call tools (Halcyon does its work through them), and
* fit: the whole download on the card, or a mixture-of-experts model that may lie partly in the
  computer's memory, because only a few of its parameters work on each token.

It downloads no model and says nothing about quality: that is what `bench.task_eval` and
`bench.code_eval` measure. `.github/workflows/new-models.yml` runs it once a week and opens an issue.
Ollama offers no interface for this list, so it reads the web page. When the page changes so much
that no model is recognised, it fails instead of reporting that nothing is new.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

LIBRARY = "https://ollama.com/library"
# The largest download that has run wholly on the 8 GB card is 6.55 GB, of which 0.92 GB is the
# vision part that is left out (core/textonly.py).
CARD_GB = 7.0
# gemma4:26b-a4b, 18 GB, runs at about 41 tokens/s with most of it in the computer's memory.
SHARED_GB = 20.0
_EXPERTS = re.compile(r"\d+b-a[\d.]+b")          # 26b-a4b: 26B parameters, 4B of them active
# Some say it only in their description. One that says it nowhere is taken for a dense model.
_EXPERTS_SAID = re.compile(r"mixture[- ]of[- ]experts|\bMoE\b|\bactive\b", re.I)


class PageChanged(RuntimeError):
    """The page no longer looks the way this reads it."""


@dataclass(frozen=True)
class Model:
    name: str
    about: str
    can: tuple[str, ...]
    updated: datetime

    @property
    def experts(self) -> bool:
        return bool(_EXPERTS_SAID.search(self.about))


@dataclass(frozen=True)
class Build:
    tag: str
    gb: float

    @property
    def experts(self) -> bool:
        return bool(_EXPERTS.search(self.tag))


def read_library(page: str) -> list[Model]:
    """The models on Ollama's library page."""
    models = []
    for part in page.split('<a href="/library/')[1:]:
        name = part.split('"', 1)[0]
        when = re.search(r'title="(\w{3} \d{1,2}, \d{4}) [^"]*UTC"', part)
        if not when:
            continue
        about = re.search(r"<p [^>]*>(.*?)</p>", part, re.S)
        labels = re.findall(r"<span[^>]*text-indigo-600[^>]*>\s*([\w-]+)\s*</span>", part)
        models.append(Model(name, " ".join(html.unescape(about[1]).split()) if about else "", tuple(labels),
                            datetime.strptime(when[1], "%b %d, %Y").replace(tzinfo=timezone.utc)))
    if not models:
        raise PageChanged(f"no model was recognised on {LIBRARY}")
    if not any("tools" in m.can for m in models):
        raise PageChanged(f"no model on {LIBRARY} seems to call tools: its labels were not recognised")
    return models


def read_builds(name: str, page: str) -> list[Build]:
    """The downloads of one model, each once. A size given as a range counts as its larger end."""
    builds: dict[str, Build] = {}
    for part in page.split(f'<a href="/library/{name}:')[1:]:
        tag = part.split('"', 1)[0]
        size = re.search(r"([\d.]+)\s?(GB|MB)(?:\s*-\s*([\d.]+)\s?(GB|MB))?", part)
        if size and tag not in builds:
            number, unit = (size[3], size[4]) if size[3] else (size[1], size[2])
            builds[tag] = Build(tag, float(number) / (1000 if unit == "MB" else 1))
    return list(builds.values())


def fitting(builds: list[Build], experts: bool = False) -> list[Build]:
    """The builds that can run here, without Apple's (mlx) ones, the largest first. `experts`: all are such models."""
    fits = [b for b in builds if "mlx" not in b.tag and b.gb <= (SHARED_GB if experts or b.experts else CARD_GB)]
    named = [b for b in fits if b.tag != "latest"] or fits      # "latest" repeats another one
    return sorted(named, key=lambda b: -b.gb)


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (new-models check)"})
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310 - a fixed https address
        return answer.read().decode("utf-8", "replace")


def find(days: int, now: datetime | None = None, get=fetch, reported: str = "") -> list[tuple[Model, list[Build]]]:
    """The models of the last `days` worth a trial, without those named in `reported`, the text of earlier reports."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    found = []
    for model in read_library(get(f"{LIBRARY}?sort=newest")):
        if model.updated < since or "tools" not in model.can or f"({LIBRARY}/{model.name})" in reported:
            continue
        page = get(f"{LIBRARY}/{model.name}/tags")
        builds = read_builds(model.name, page)
        if not builds and f"/library/{model.name}:cloud" in page:
            continue                     # runs only on Ollama's own servers: nothing to download
        if not builds:
            raise PageChanged(f"no download was recognised for {model.name}")
        if fits := fitting(builds, model.experts):
            found.append((model, fits))
    return found


def report(found: list[tuple[Model, list[Build]]], markdown: bool) -> str:
    lines = []
    for model, builds in found:
        sizes = ", ".join(f"{b.tag} {b.gb:g} GB{' (shared with memory)' if b.gb > CARD_GB else ''}" for b in builds[:3])
        head = f"- [ ] **[{model.name}]({LIBRARY}/{model.name})**" if markdown else model.name
        lines.append(f"{head} ({model.updated:%d %b %Y}; {', '.join(model.can)}): {sizes}\n  {model.about}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="New models on Ollama that could run on an 8 GB card")
    parser.add_argument("--days", type=int, default=8, help="how far back to look (default 8)")
    parser.add_argument("--markdown", action="store_true", help="as a checklist for a GitHub issue")
    parser.add_argument("--reported", type=Path, help="earlier --markdown reports: leave out the models in them")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    found = find(args.days, reported=args.reported.read_text(encoding="utf-8") if args.reported else "")
    if found:
        print(report(found, args.markdown))
    else:
        print(f"Nothing new in the last {args.days} days that could run here.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
