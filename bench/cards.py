"""
What could Halcyon run on a card larger than the one it is developed on?

    python -m bench.cards --out results                      # every candidate below
    python -m bench.cards --out results qwen3.6:27b          # one model
    python -m bench.cards --out results --report             # the table so far; nothing is run

Halcyon is developed on an 8 GB card, so what it recommends for a larger one was an estimate. This
runs on a borrowed 24 GB card (bench/colab/larger_cards.ipynb) and measures, for each model:

* memory: what Ollama needs for it at three context lengths, on a card where it fits whole. That
  figure belongs to the model, so the smallest card it fits is worked out from it, with the same
  allowances as core/vram.py (the large Whisper, the desktop, headroom). No smaller card is imitated;
* everyday Turkish and English (bench/turkish_eval.py), technical tasks through the tool loop
  (bench/task_eval.py) and the hard code set (bench/code_eval.py);
* speed, which belongs to the card it was measured on and says little about another one.

A model is pulled, copied without its vision part as the installer does, measured and removed. What
is finished is kept in --out, so a session that ends early goes on from there when run again.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from core.textonly import NotInspectable, text_name, text_only_modelfile
from core.vram import DEFAULT_RESERVED_GIB, HEADROOM_GIB, RUNNER_DEFAULT_GIB, WHISPER_GIB

OLLAMA = "http://127.0.0.1:11434"
CARDS_GB = (8, 10, 12, 16, 24, 32)
CONTEXTS = (8192, 16384, 32768)

# Smallest first, so that a session cut short has measured whole cards. What runs today comes first:
# the others are only worth something against it.
CANDIDATES = (
    "mimo-v2.6:9b",
    "gemma4:12b-it-qat",
    "bonsai-2:27b",
    "gpt-oss:20b",
    "gemma4:26b-a4b",
    "qwen3.5:27b",             # what core/vram.py gives a large card today, on an estimated size
    "qwen3.6:27b",
    "inkling-2-mini:26b-a5b",
    "muse-glimmer-1.5:30b",
    "qwen3.6:35b-a3b",
)

EXAMS = {
    "turkish": (["bench.turkish_eval", "--how", "both", "--model"], r"(\d+)/(\d+) clean"),
    "english": (["bench.turkish_eval", "--lang", "en", "--how", "both", "--model"], r"(\d+)/(\d+) clean"),
    "tasks": (["bench.task_eval", "--seeds", "7,8", "--model"], r": (\d+)/(\d+) task runs passed"),
    "code": (["bench.code_eval", "--set", "hard", "--max-tokens", "3000"], r"=> (\d+)/(\d+) passed"),
}


def smallest_card(needed_gib: float) -> int | None:
    """The smallest card, in GB, that holds the model beside the rest of Halcyon and a desktop."""
    whole = needed_gib + WHISPER_GIB["large-v3-turbo"] + DEFAULT_RESERVED_GIB + HEADROOM_GIB
    return next((card for card in CARDS_GB if whole <= card), None)


def score(name: str, output: str) -> list[int] | None:
    """[passed, all] from what an exam printed, its parts added up; None when it printed no result."""
    found = re.findall(EXAMS[name][1], output)
    return [sum(int(a) for a, _ in found), sum(int(b) for _, b in found)] if found else None


def speed(output: str) -> float | None:
    found = re.search(r"median speed ([\d.]+) tok/s", output)
    return float(found.group(1)) if found else None


def report(results: list[dict]) -> str:
    lines = ["| Model | Memory at 8k / 16k / 32k (GiB) | Smallest card at 8k | Everyday Turkish | Everyday English | Tool tasks | Hard code | Speed here |",
             "|---|---|---|---|---|---|---|---|"]
    for result in results:
        memory = result.get("memory", {})
        needed = memory.get(str(CONTEXTS[0]))
        card = smallest_card(needed) if needed else None
        cells = [f"`{result['model']}`",
                 " / ".join(f"{memory[str(c)]:.1f}" if str(c) in memory else "-" for c in CONTEXTS),
                 f"{card} GB" if card else "none" if needed else "-",
                 *("/".join(map(str, result[name])) if result.get(name) else "-" for name in EXAMS),
                 f"{result['speed']:.0f} tok/s" if result.get("speed") else "-"]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- running


def _get(path: str) -> dict:
    with urllib.request.urlopen(OLLAMA + path, timeout=30) as response:
        return json.load(response)


def _ollama(*arguments: str) -> str:
    done = subprocess.run(["ollama", *arguments], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError(f"ollama {' '.join(arguments)}: {done.stderr.strip()[-300:]}")
    return done.stdout


def without_vision(model: str, folder: Path) -> str:
    """The name to measure: a copy without the vision part, as setup makes, or the model itself."""
    try:
        modelfile = text_only_modelfile(_ollama("show", model, "--modelfile"))
    except NotInspectable:
        return model
    if modelfile is None:
        return model
    path = folder / "Modelfile"
    path.write_text(modelfile, encoding="utf-8")
    _ollama("create", text_name(model), "-f", str(path))
    path.unlink()
    return text_name(model)


def believable(needed_gib: float, files_gib: float) -> bool:
    """
    Could a model with files this large need only this much? For a model that ships with a small draft
    model beside it (gemma4:26b-a4b, muse-glimmer-1.5, inkling-2-mini, qwen3.5:0.8b), Ollama 0.40
    gave 1 to 3 GiB for 17 GiB of files: about the draft's share alone.
    """
    return needed_gib >= 0.7 * files_gib


def files_gib(model: str) -> float:
    return next((entry["size"] / 2**30 for entry in _get("/api/tags").get("models", []) if entry["name"] == model), 0.0)


def measure_memory(model: str) -> dict[str, float]:
    from bench.vram import ollama_footprint, settle, unload_all

    needed, files = {}, files_gib(model)
    for context in CONTEXTS:
        unload_all()
        before = settle()
        size, on_gpu = ollama_footprint(model, context)
        if not believable(size, files):
            # What the card itself lost, less the runner's own part, which Ollama's figures leave out too.
            size = on_gpu = (settle() - before) / 1024 - RUNNER_DEFAULT_GIB
            if not believable(size, files):
                print(f"  {context // 1024}k: not whole on this card", flush=True)
                break
        print(f"  {context // 1024}k: needs {size:.2f} GiB, {on_gpu:.2f} on the card", flush=True)
        if on_gpu < size - 0.01:
            break                               # not whole on this card: the figure would be of another layout
        needed[str(context)] = round(size, 2)
    unload_all()
    return needed


def measure(model: str, folder: Path, keep: bool) -> dict:
    """Measure what is not measured yet, saving after each part."""
    record = folder / f"{re.sub(r'[^a-z0-9.-]+', '_', model)}.json"
    result = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {"model": model}
    if "memory" in result and all(result.get(exam, [0])[0] for exam in EXAMS):
        print(f"{model}: already measured", flush=True)
        return result
    print(f"\n##### {model}", flush=True)
    had = {entry["name"] for entry in _get("/api/tags").get("models", [])}
    _ollama("pull", model)
    name = without_vision(model, folder)

    if any(not believable(gib, files_gib(name)) for gib in result.get("memory", {}).values()):
        del result["memory"]                    # saved before believable() existed

    for exam in EXAMS:
        if result.get(exam) and not result[exam][0]:
            del result[exam]                    # nothing right at all is more often a fault of ours: ask again

    def save() -> None:
        record.write_text(json.dumps(result, indent=1), encoding="utf-8")

    if "memory" not in result:
        result["memory"] = measure_memory(name)
        result["card"] = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                        capture_output=True, text=True).stdout.strip()
        save()
    for exam, (command, _) in EXAMS.items():
        if exam in result:
            continue
        started = time.perf_counter()
        arguments = [sys.executable, "-m", *command, name]
        if exam in ("turkish", "english"):
            arguments += ["--out", str(record.with_suffix(f".{exam}.json"))]
        done = subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", errors="replace")
        record.with_suffix(f".{exam}.log").write_text(done.stdout + done.stderr, encoding="utf-8")
        found = score(exam, done.stdout) if done.returncode == 0 else None
        print(f"  {exam}: {'/'.join(map(str, found)) if found else 'NO RESULT, see the log'}"
              f" ({time.perf_counter() - started:.0f} s)", flush=True)
        if not found:
            print("    " + ((done.stderr or done.stdout).strip().splitlines() or ["it printed nothing"])[-1][:300], flush=True)
        if found:
            result[exam] = found
            if exam == "code":
                result["speed"] = speed(done.stdout)
            save()
    if not keep:
        for made in {name, model} - had:        # never a model that was here before
            _ollama("rm", made)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", help="Ollama model names (default: every candidate)")
    parser.add_argument("--out", type=Path, required=True, help="folder for the results")
    parser.add_argument("--keep", action="store_true", help="leave the pulled models on the disk")
    parser.add_argument("--report", action="store_true", help="print the table of what is measured")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args.out.mkdir(parents=True, exist_ok=True)
    if not args.report:
        for model in args.models or CANDIDATES:
            try:
                measure(model, args.out, args.keep)
            except (RuntimeError, OSError) as exc:      # one model that will not load must not end the night
                print(f"  {model} left out: {exc}", flush=True)
    results = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(args.out.glob("*.json"))
               if not path.name.endswith((".turkish.json", ".english.json"))]
    order = {model: i for i, model in enumerate(CANDIDATES)}
    print("\n" + report(sorted(results, key=lambda r: order.get(r["model"], len(order)))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
