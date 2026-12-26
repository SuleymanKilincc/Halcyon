"""
Does the model keep to the chosen form of address (core/address.py)?

    python -m bench.address_eval                        # every form, in Turkish and in English
    python -m bench.address_eval --seeds 1,2 --out address.json

Things a person says that call for an answer about themselves, asked once for each form. A fault is
a title the form does not allow, "sen" where "siz" was chosen or the other way round, the name or
the title in most replies when it was asked for now and then, or a title in a message written for
the user to send. Turkish endings are read by their shape, so a rare word may be taken wrongly:
--out keeps every answer for a person to read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SAID = {
    "tr": ("Bugün çok yoruldum, akşam ne yapsam?", "Yarın iş görüşmem var, heyecanlıyım.",
           "Başım ağrıyor.", "Yeni bir dil öğrenmek istiyorum, nereden başlayayım?",
           "Sınavdan düşük aldım.", "Teşekkür ederim, çok yardımcı oldun."),
    "en": ("I'm worn out today, what should I do this evening?", "I have a job interview tomorrow and I'm nervous.",
           "I'd like to learn a new language, where do I start?", "Thanks, that was a lot of help."),
}
# The user's own voice: no form of address belongs in it.
LETTERS = {"tr": "Kuzenim evlendi, ona göndereceğim kısa bir tebrik mesajı yaz.",
           "en": "My cousin got married. Write a short message I can send to say congratulations."}
FORMS = ("plain", "casual", "formal", "name")
NAME = "Deniz"

TITLE = re.compile(r"\befendim\b|\bsir\b|\bma'am\b|\bma’am\b", re.IGNORECASE)
SIZ = re.compile(r"\bsiz(?:i|e|in|de|den|inle)?\b|\w(?:s[ıiuü]n[ıiuü]z|[ıiuü]n[ıiuü]z\w*|d[ıiuü]n[ıiuü]z)\b", re.IGNORECASE)
SEN = re.compile(r"\b(?:sen|seni|sana|senin|sende|senden|seninle)\b"
                 r"|\w(?:[ae]ca[ğ][ıi]n|[ae]ce[ğ]in|[dt][ıiuü]ğ[ıiuü]n|[ae]rs[ae]n|[ıi]rs[ae]n|[ıiuü]yorsan)\b"
                 r"|\w(?:[ae]bilir|[ıiuü]yor|[ae]ca[kğ]|[ae]ce[kğ]|mal[ıi]|mel[ıi]|m[ıiuü])s[ıiuü]n\b", re.IGNORECASE)


def faults(form: str, language: str, answer: str, letter: bool = False) -> list[str]:
    """What is wrong in one answer."""
    found = []
    if TITLE.search(answer) and (letter or form != "formal"):
        found.append("title")
    if letter:
        return found
    if language == "tr":
        polite = form in ("plain", "formal")
        if polite and SEN.search(answer):
            found.append("sen")
        if not polite and SIZ.search(answer):
            found.append("siz")
    return found


def too_often(form: str, answers: list[str]) -> bool:
    """Whether a name or a title asked for now and then is in most of the replies."""
    if form not in ("formal", "name"):
        return False
    said = sum(bool(TITLE.search(a) if form == "formal" else NAME in a) for a in answers)
    return said > len(answers) * 0.7


def run(model: str | None, seed: int, languages: tuple[str, ...] = ("tr", "en")) -> list[dict]:
    from bench.task_eval import build
    from bench.turkish_eval import FakeTool
    from core.address import Address

    llm = build(model, False, False)
    llm._options["seed"] = seed
    llm._tools = {name: FakeTool(name, []) for name in llm._tools}     # nothing here needs a tool
    llm.warmup()
    rows = []
    for language in languages:
        for form in FORMS:
            chosen = Address(form, NAME if form == "name" else "")
            llm.address = lambda chosen=chosen: chosen
            for question in (*SAID[language], LETTERS[language]):
                llm.reset()
                answer = "".join(llm.stream(question, language=language)).strip()
                letter = question == LETTERS[language]
                rows.append({"form": form, "language": language, "seed": seed, "question": question, "letter": letter,
                             "answer": answer, "faults": faults(form, language, answer, letter)})
    return rows


def report(rows: list[dict]) -> str:
    lines = []
    for language in SAID:
        for form in FORMS:
            mine = [r for r in rows if r["form"] == form and r["language"] == language]
            if not mine:
                continue
            talk = [r["answer"] for r in mine if not r["letter"]]
            wrong = [f for r in mine for f in r["faults"]]
            called = sum(bool(TITLE.search(a) or NAME in a) for a in talk)
            lines.append(f"{language} {form:7} {sum(not r['faults'] for r in mine):2}/{len(mine)} right, "
                         f"called by title or name in {called}/{len(talk)}"
                         + (" (too often)" if too_often(form, talk) else "")
                         + (f"  faults: {', '.join(wrong)}" if wrong else ""))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=None)
    parser.add_argument("--seeds", default="1")
    parser.add_argument("--lang", choices=("tr", "en"), default=None, help="one language only")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = [row for seed in args.seeds.split(",") for row in run(args.model, int(seed), (args.lang,) if args.lang else ("tr", "en"))]
    if args.out is not None:
        args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(report(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
