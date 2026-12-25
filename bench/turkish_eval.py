"""
How well does a model hold an everyday conversation in Turkish?

    python -m bench.turkish_eval                                  # the general model, typed and spoken
    python -m bench.turkish_eval --model gemma4:26b-a4b --how typed
    python -m bench.turkish_eval --out mimo.json                  # keep every answer
    python -m bench.turkish_eval --compare mimo.json tuned.json   # question by question

A hundred questions (bench/turkish_questions.txt) go through the assistant as it really runs,
with its persona, its statements and the note after each question that some models get. The tools
are fakes: none of these questions needs one, so calling one is a fault.

An answer is clean when none of these is found: longer than the question deserves, a heading or a
table, an emoji, an offer of more help at the end, today's date brought up unasked, letters of
another script, not in Turkish, the same words over and over, a tool call, a fact missing or wrong.

What it cannot tell: whether the Turkish is good. An answer can pass and still be a sentence nobody
would say. For that a person has to read the answers, which is why --out keeps them all.

The questions are for measuring only. A model trained on them, or an instruction tuned while
looking at their answers, would make the score mean nothing. The ten questions MiMo's note was
tuned on in December 2026 are not among them for that reason.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

QUESTIONS = Path(__file__).parent / "turkish_questions.txt"

MONTHS = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim",
          "kasım", "aralık")
DAYS = ("pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar")

OFFER = re.compile(r"(ister misin|isterseniz|istersen|yardımcı olabilirim|yardımcı olayım|devam edelim)[^.!?]*[.?!]?\s*$")
HEADING = re.compile(r"^\s*#|\|\s*-{3}", re.M)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
# Cyrillic, Arabic, Chinese, Japanese and Korean: small models slip into them in mid-sentence.
OTHER_SCRIPT = re.compile("[\u0400-\u04FF\u0600-\u06FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]")


@dataclass(frozen=True)
class Question:
    id: str
    group: str
    text: str
    most: int                                  # sentences; more than this is too long
    must: tuple[tuple[str, ...], ...] = ()     # every group must be found; a group is "any of"


def load(path: Path = QUESTIONS) -> list[Question]:
    questions, group = [], ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            group = line[3:].strip()
        elif line.strip() and not line.startswith("#"):
            key, most, text, must = (part.strip() for part in line.split(" |", 3))
            facts = tuple(tuple(way.strip() for way in fact.split("/")) for fact in must.split(";") if fact.strip())
            questions.append(Question(key, group, text, int(most), facts))
    return questions


def lower(text: str) -> str:
    """Lower case as Turkish has it: I is ı and İ is i, where str.lower gives i and i with a dot over it."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def sentences(text: str) -> int:
    plain = re.sub(r"[*#`|_]", "", text)
    return sum(1 for part in re.split(r"(?<=[.!?…])[\"”’')]*\s+|\n+", plain) if len(part.strip()) > 2)


def holds(text: str, way: str) -> bool:
    """
    Is `way` in the answer, at the start of a word? Turkish adds its endings after the word, so
    "ay" is found in "ayın" but not in "olay". A number has to stand alone: 3 is not in 30, and is
    in "3'tür" and "3 saat".
    """
    end = r"(?![\d])(?![.,]\d)" if way[-1].isdigit() else ""
    begin = r"(?<![\w])(?<!\d[.,])" if way[0].isdigit() else r"(?<!\w)"
    return re.search(begin + re.escape(way) + end, text) is not None


def repeats(text: str) -> bool:
    words = re.findall(r"\w+", text)
    return any(words[i:i + 3] == words[i + 3:i + 6] == words[i + 6:i + 9]
               or words[i:i + 2] == words[i + 2:i + 4] == words[i + 4:i + 6] == words[i + 6:i + 8]
               for i in range(len(words) - 7))


def judge(question: Question, answer: str, calls: list[str] | tuple[str, ...] = (),
          today: datetime.date | None = None) -> list[str]:
    """The faults found in an answer; empty when it is clean."""
    from voice.language import guess_language

    if not answer.strip():
        return ["empty"]
    today = today or datetime.date.today()
    text, asked = lower(answer), lower(question.text)
    faults = []
    if sentences(answer) > question.most:
        faults.append("long")
    if HEADING.search(answer):
        faults.append("heading")
    if EMOJI.search(answer):
        faults.append("emoji")
    if OFFER.search(text):
        faults.append("offer")
    for word in (str(today.year), MONTHS[today.month - 1], DAYS[today.weekday()]):
        if holds(text, word) and word not in asked and "date" not in faults:
            faults.append("date")
    if OTHER_SCRIPT.search(answer):
        faults.append("script")
    # The ending of a number ("15'i", "240'in") reads as the English words "i" and "in", so it is left out.
    # A translation into English is asked for once, and is right when it holds the English words.
    if "ingilizceye" not in asked and guess_language(re.sub(r"\d['’]\w+", " ", answer), fallback="tr") != "tr":
        faults.append("language")
    if repeats(text):
        faults.append("repeats")
    if calls:
        faults.append("tool")
    if any(not any(holds(text, way) for way in fact) for fact in question.must):
        faults.append("fact")
    return faults


class FakeTool:
    def __init__(self, name: str, calls: list[str]) -> None:
        self.name, self._calls = name, calls

    def invoke(self, arguments: dict) -> str:
        self._calls.append(self.name)
        return "No result."


def run(model: str | None, spoken: bool, questions: list[Question], seed: int) -> list[dict]:
    from bench.task_eval import build

    llm = build(model, False, spoken)
    llm._options["seed"] = seed
    calls: list[str] = []
    llm._tools = {name: FakeTool(name, calls) for name in llm._tools}
    llm.warmup()
    rows = []
    for question in questions:
        llm.reset()
        calls.clear()
        started = time.perf_counter()
        try:
            answer = "".join(str(piece) for piece in llm.stream(question.text, language="tr")).strip()
        except Exception as exc:  # noqa: BLE001
            # A server that stopped is not a model that failed: no score at all is better than a wrong one.
            raise SystemExit(f"{llm.model} stopped answering at '{question.id}': {exc}") from exc
        rows.append({"model": llm.model, "how": "spoken" if spoken else "typed", "seed": seed, "id": question.id,
                     "group": question.group, "question": question.text, "answer": answer, "calls": list(calls),
                     "faults": judge(question, answer, calls), "seconds": round(time.perf_counter() - started, 2)})
    return rows


def report(rows: list[dict]) -> str:
    lines = []
    for how in dict.fromkeys(row["how"] for row in rows):
        part = [row for row in rows if row["how"] == how]
        clean = sum(not row["faults"] for row in part)
        faults = Counter(fault for row in part for fault in row["faults"])
        groups = "  ".join(
            f"{group} {sum(not r['faults'] for r in part if r['group'] == group)}/{sum(r['group'] == group for r in part)}"
            for group in dict.fromkeys(row["group"] for row in part))
        lines += [f"{part[0]['model']} {how}: {clean}/{len(part)} clean, "
                  f"{sum(len(r['answer']) for r in part) / len(part):.0f} characters, "
                  f"{sum(r['seconds'] for r in part) / len(part):.1f} s an answer",
                  f"  {groups}", "  faults: " + (", ".join(f"{k} {n}" for k, n in faults.most_common()) or "none")]
    return "\n".join(lines)


def compare(first: list[dict], second: list[dict]) -> str:
    """
    The two runs question by question. Only the questions where they differ say anything, so the
    chance given is the sign test's: how often a split this uneven comes up between equal models.
    """
    def key(row: dict) -> tuple:
        return row["how"], row["seed"], row["id"]

    other = {key(row): row for row in second}
    pairs = [(row, other[key(row)]) for row in first if key(row) in other]
    if not pairs:
        return "The two runs have no question in common."
    better = [b["id"] for a, b in pairs if a["faults"] and not b["faults"]]
    worse = [b["id"] for a, b in pairs if b["faults"] and not a["faults"]]
    n, k = len(better) + len(worse), max(len(better), len(worse))
    chance = min(1.0, 2 * sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n) if n else 1.0
    return (f"{pairs[0][0]['model']} -> {pairs[0][1]['model']}, {len(pairs)} answers each: "
            f"{sum(not a['faults'] for a, _ in pairs)} -> {sum(not b['faults'] for _, b in pairs)} clean\n"
            f"  better in {len(better)}: {', '.join(better) or '-'}\n  worse in {len(worse)}: {', '.join(worse) or '-'}\n"
            f"  chance of a split this uneven between equal models: {chance:.3f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=None, help="the model to test (default: the 8 GB profile's)")
    parser.add_argument("--how", choices=("typed", "spoken", "both"), default="both")
    parser.add_argument("--seeds", default="1", help="comma-separated seeds; one full run per seed")
    parser.add_argument("--only", default="", help="comma-separated question ids or groups")
    parser.add_argument("--out", type=Path, default=None, help="write every answer to this JSON file")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("FIRST", "SECOND"), default=None)
    parser.add_argument("--rescore", type=Path, default=None, help="judge a saved run again with the current rules")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    def read(path: Path) -> list[dict]:
        return json.loads(path.read_text(encoding="utf-8"))

    if args.compare:
        print(compare(*(read(path) for path in args.compare)))
        return 0
    questions = load()
    if args.rescore:
        known = {question.id: question for question in questions}
        rows = [row for row in read(args.rescore) if row["id"] in known]
        for row in rows:
            row["faults"] = judge(known[row["id"]], row["answer"], row["calls"])
        print(report(rows))
        return 0
    wanted = {name.strip() for name in args.only.split(",") if name.strip()}
    questions = [q for q in questions if not wanted or {q.id, q.group} & wanted]
    rows = []
    for spoken in {"typed": (False,), "spoken": (True,), "both": (False, True)}[args.how]:
        for seed in (int(s) for s in args.seeds.split(",")):
            rows += run(args.model, spoken, questions, seed)
    print(report(rows), flush=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
