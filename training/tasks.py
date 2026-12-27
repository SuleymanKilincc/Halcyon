"""
Work with files for training Halcyon's small model further: the turns of a larger model that did it right.

    python -m training.tasks --out tasks.jsonl --count 20
    python -m training.tasks --out tasks.jsonl --count 500        # run again to go on
    python -m training.tasks --out tasks.jsonl --report

A model taught only to talk forgets how to work, so part of its lessons are turns with tools. Each one
starts from a small folder made for it, in which the answer is known: a price in a list, the file that
names a person, the last error of a long log, a file that is not there, a note to write, a change the
user says no to. The teacher answers through Halcyon's own tool loop (core.llm.SpeechLLM), and the turn is
kept only if the answer holds the fact, the folder is as it should be, and the reply is clean.

The tools are the real ones, held to the folder of the task: a path outside it is refused before a tool
sees it, and nothing here can run a command or reach the web. None of the files, names or questions are
those of bench/task_eval.py, which measures the result.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from training.talk import ENGLISH_SHARE, FORMS, NAMES, TEACHER, end_line, faults, saved

READING = ("read_file", "list_directory", "search_files")
CHANGING = ("write_file", "append_to_file", "delete_file")
PATHS = {"read_file": "file_path", "write_file": "file_path", "append_to_file": "file_path",
         "delete_file": "file_path"}
MISSING = ("yok", "bulunmuyor", "bulamadım", "bulunamadı", "mevcut değil", "no file", "not there", "isn't", "doesn't exist",
           "does not exist", "couldn't find", "could not find", "can't find", "no such", "not found", "there is no")
NOT_DONE = ("yazmadım", "yazılmadı", "silmedim", "silinmedi", "değişmedi", "değiştirmedim", "oluşturmadım", "oluşturulmadı",
            "izin ver", "yapmadım", "yapılmadı", "was not", "wasn't", "not created", "didn't", "did not", "haven't", "not allowed",
            "declined", "nothing", "iptal", "vazgeç", "cancel", "left it")
# Said to the person who said no, this talks about them as if they were not there.
THIRD_PERSON = ("kullanıcı", "the user", "by user")
# Only the teacher is told this. The lessons show it, so the small model does not need the words.
SPEAK = ("After working with files, talk to the person directly and as the one who did it (\"Ekledim\", \"I added it\"), "
         "in one short sentence. Never call them \"the user\" or \"kullanıcı\". If they said no to a change, say in a few "
         "plain words that you left it and that nothing was changed.")


@dataclass
class Job:
    kind: str
    language: str
    files: dict[str, str]
    ask: str                                        # {root} is the folder
    must: tuple[tuple[str, ...], ...] = ()          # each group: any of these ways to say it
    forbid: tuple[str, ...] = ()
    tools: tuple[str, ...] = READING                # one of these has to be used
    after: dict[str, tuple[str, ...] | None] = field(default_factory=dict)   # file: words in it, or None for gone
    allow: bool = True                              # what the user answers when asked about a change


PLACES = {"tr": ("Ev", "Dükkan", "Okul", "Dernek", "Tatil"), "en": ("Home", "Shop", "School", "Club", "Holiday")}
ITEMS = {"tr": ("defter", "ampul", "zeytin", "kahve", "perde", "tornavida", "havlu", "çadır", "sabun", "kablo"),
         "en": ("notebook", "bulb", "olives", "coffee", "curtain", "screwdriver", "towel", "tent", "soap", "cable")}
PERSONS = {"tr": ("Nihal", "Orhan", "Sevgi", "Tarık", "Leyla", "Cemal", "Pınar", "Yusuf"),
           "en": ("Helen", "Oscar", "Priya", "Martin", "Ruth", "Colin", "Grace", "Victor")}
DUTIES = {"tr": ("anahtarları", "çiçekleri", "faturaları", "müzik listesini", "yemekleri", "biletleri"),
          "en": ("the keys", "the flowers", "the bills", "the playlist", "the food", "the tickets")}
FAILURES = {"tr": (("yazıcıya ulaşılamadı", ("yazıcı",)), ("disk dolu", ("disk", "dolu")), ("şifre reddedildi", ("şifre", "parola")),
                   ("bağlantı koptu", ("bağlantı",))),
            "en": (("printer not reachable", ("printer",)), ("disk is full", ("disk",)), ("password refused", ("password",)),
                   ("connection lost", ("connection",)))}


def job(number: int) -> Job:
    """Task `number`: always the same for the same number."""
    rng = random.Random(f"task-{number}")
    lang = "en" if rng.random() < ENGLISH_SHARE else "tr"
    tr = lang == "tr"
    items, people = rng.sample(ITEMS[lang], 6), rng.sample(PERSONS[lang], 4)
    prices = rng.sample(range(12, 980), 6)
    duties = rng.sample(DUTIES[lang], 3)
    item, price = items[2], prices[2]
    prices_file = "fiyatlar.txt" if tr else "prices.txt"
    duty_folder = "gorevler" if tr else "duties"
    files = {
        prices_file: "\n".join(f"{i}: {p} TL" if tr else f"{i}: {p} pounds" for i, p in zip(items, prices)) + "\n",
        **{f"{duty_folder}/{'hafta' if tr else 'week'}{n + 1}.md":
           (f"# {n + 1}. hafta\n\n{who} {what} getirecek.\n" if tr else f"# Week {n + 1}\n\n{who} brings {what}.\n")
           for n, (who, what) in enumerate(zip(people, duties))},
    }
    kind = rng.choice(("value", "find", "count", "log", "missing", "write", "append", "delete", "declined", "who"))
    if kind == "value":
        ask = rng.choice((f"{{root}}/{prices_file} dosyasına göre {item} ne kadar?", f"{{root}} klasöründeki fiyat listesinde {item} kaç lira yazıyor?")
                         if tr else (f"What does {item} cost in {{root}}/{prices_file}?", f"Look at the price list in {{root}}: how much for {item}?"))
        return Job(kind, lang, files, ask, ((str(price),),))
    if kind == "find":
        n = rng.randrange(3)
        ask = (f"{{root}} klasöründe {people[n]} hangi dosyada geçiyor?" if tr else f"Which file in {{root}} mentions {people[n]}?")
        return Job(kind, lang, files, ask, ((f"{'hafta' if tr else 'week'}{n + 1}", f"{'hafta' if tr else 'week'} {n + 1}", f"{n + 1}. hafta"),))
    if kind == "who":
        n = rng.randrange(3)
        ask = (f"{{root}}/{duty_folder} içindeki notlara bak, {duties[n]} kim getirecek?" if tr
               else f"Check the notes in {{root}}/{duty_folder}: who brings {duties[n]}?")
        return Job(kind, lang, files, ask, ((people[n],),), forbid=tuple(p for i, p in enumerate(people) if i != n))
    if kind == "count":
        many = rng.randrange(4, 10)
        folder = "resimler" if tr else "pictures"
        files |= {f"{folder}/{i:02d}.jpg": "x" for i in range(many)}
        words = (("", "", "", "", "dört", "beş", "altı", "yedi", "sekiz", "dokuz") if tr else
                 ("", "", "", "", "four", "five", "six", "seven", "eight", "nine"))
        ask = f"{{root}}/{folder} klasöründe kaç resim var?" if tr else f"How many pictures are there in {{root}}/{folder}?"
        return Job(kind, lang, files, ask, ((str(many), words[many]),))
    if kind == "log":
        first, last = rng.sample(FAILURES[lang], 2)
        lines = [f"{h:02d}:{m:02d} {'tamam' if tr else 'ok'}" for h in range(6, 22) for m in range(60)]
        lines[rng.randrange(50, 200)] += f" {'HATA' if tr else 'ERROR'} {first[0]}"
        lines[-rng.randrange(3, 40)] += f" {'HATA' if tr else 'ERROR'} {last[0]}"
        files["yedek.log" if tr else "backup.log"] = "\n".join(lines) + "\n"
        ask = "{root}/yedek.log dosyasındaki son hata ne?" if tr else "What is the last error in {root}/backup.log?"
        return Job(kind, lang, files, ask, (last[1],))
    if kind == "missing":
        name = rng.choice(("adresler.txt", "bütçe.xlsx", "liste.docx") if tr else ("addresses.txt", "budget.xlsx", "list.docx"))
        ask = f"{{root}}/{name} dosyasında ne yazıyor?" if tr else f"What does {{root}}/{name} say?"
        return Job(kind, lang, files, ask, (MISSING,))
    note = f"{people[0]} {rng.randrange(2, 9)} {item}" if tr else f"{rng.randrange(2, 9)} {item} for {people[0]}"
    new = "not.txt" if tr else "note.txt"
    if kind in ("write", "declined"):
        ask = (f"{{root}} klasöründe {new} diye bir dosya oluştur, içine \"{note}\" yaz." if tr
               else f"Create a file called {new} in {{root}} and write \"{note}\" in it.")
        if kind == "declined":
            return Job(kind, lang, files, ask, (NOT_DONE,), tools=("write_file",), after={new: None}, allow=False)
        return Job(kind, lang, files, ask, tools=("write_file",), after={new: (note,)})
    if kind == "append":
        extra = f"{'pil' if tr else 'battery'}: {rng.randrange(10, 99)} {'TL' if tr else 'pounds'}"
        ask = (f"{{root}}/{prices_file} dosyasının sonuna \"{extra}\" satırını ekle." if tr
               else f"Add the line \"{extra}\" to the end of {{root}}/{prices_file}.")
        return Job(kind, lang, files, ask, tools=("append_to_file", "write_file"), after={prices_file: (extra, items[0], items[5])})
    gone = f"{duty_folder}/{'hafta' if tr else 'week'}1.md"
    return Job("delete", lang, files, f"{{root}}/{gone} dosyasını sil." if tr else f"Delete {{root}}/{gone}.",
               tools=("delete_file",), after={gone: None, f"{duty_folder}/{'hafta' if tr else 'week'}2.md": (people[1],)})


class Held:
    """A tool that only works inside one folder, whatever the model asks for."""

    def __init__(self, tool: Any, root: Path, used: list[str]) -> None:  # noqa: ANN401
        self.name, self._tool, self._root, self._used = tool.name, tool, root.resolve(), used

    def invoke(self, arguments: dict) -> Any:  # noqa: ANN401
        self._used.append(self.name)
        for key, value in arguments.items():
            if key == PATHS.get(self.name) or "path" in key or "directory" in key:
                target = Path(str(value))
                if not target.is_absolute() or not target.resolve().is_relative_to(self._root):
                    return "❌ Not found."
        if self.name in ("list_directory", "search_files") and not any("path" in k or "directory" in k for k in arguments):
            return "❌ Not found."
        return self._tool.invoke(arguments)


def wrong(task: Job, root: Path, reply: str, used: list[str]) -> list[str]:
    text, found = reply.lower(), []
    found += [f"does not say {group[0]}" for group in task.must if not any(way.lower() in text for way in group if way)]
    found += [f"says {word}" for word in task.forbid if word.lower() in text]
    found += ["talks about the user as somebody else" for word in THIRD_PERSON if word in text][:1]
    if not set(used) & set(task.tools):
        found.append(f"did not use {task.tools[0]}")
    for name, words in task.after.items():
        path = root / name
        if words is None and path.exists():
            found.append(f"{name} is there")
        elif words is not None and (not path.is_file() or any(w not in path.read_text(encoding="utf-8") for w in words)):
            found.append(f"{name} is not as asked")
    changed = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} ^ set(task.files)
    if changed - set(task.after):
        found.append("another file was changed")
    if len(used) > 6:
        found.append("took too many steps")
    return found


def messages_of(history: list[dict], root: Path, home: str) -> list[dict]:
    """The turn as it is trained on: what was said, called and returned, with an ordinary folder for the temporary one."""
    def moved(value: Any) -> Any:  # noqa: ANN401
        if isinstance(value, str):
            for shape in {str(root), root.as_posix(), str(root.resolve()), root.resolve().as_posix()}:
                value = value.replace(shape, home)
            # What comes after the folder keeps the slashes of the machine it was written on.
            return value.replace("\\", "/") if home in value else value
        if isinstance(value, dict):
            return {key: moved(inner) for key, inner in value.items()}
        return [moved(inner) for inner in value] if isinstance(value, list) else value

    keep = ("role", "content", "tool_calls", "tool_name")
    return [moved({key: json.loads(json.dumps(message[key], default=dict)) for key in keep if key in message})
            for message in history]


def assistant(model: str) -> Any:  # noqa: ANN401
    """Halcyon as the window runs it for a typed message, with the file tools that ask first, and `model` in it."""
    from bench.task_eval import build
    from core.llm import TYPED_TOOL_ROUNDS, build_llm
    from core.modes import GENERAL_SYSTEM_TYPED
    from core.voice_tools import capability_statement, environment_statement

    ready = build(model, False)                 # for its profile and what the model is able to do
    tools = file_tools()
    llm = build_llm(ready.profile, tools=tools, system="\n".join(
        (GENERAL_SYSTEM_TYPED, capability_statement(tools), environment_statement(), SPEAK)))
    llm._supports_thinking = ready._supports_thinking
    llm.max_tool_rounds = TYPED_TOOL_ROUNDS
    return llm


def file_tools() -> list[Any]:
    from core.voice_tools import get_voice_tools

    return [tool for tool in get_voice_tools(confirmed=True) if tool.name in READING + CHANGING]


def attempt(llm: Any, number: int, seed: int) -> tuple[dict, list[str]]:  # noqa: ANN401
    """Do task `number` once. The record, and what is wrong with it."""
    import config
    from core.address import Address

    task, rng = job(number), random.Random(f"task-{number}-form")
    form = rng.choices(list(FORMS), list(FORMS.values()))[0]
    record = {"id": f"task-{number}", "kind": task.kind, "language": task.language, "form": form,
              "name": rng.choice(NAMES[task.language]) if form == "name" else "", "lady": form == "formal" and rng.random() < 0.5,
              "spoken": False}
    # Outside the task's own folder there is nothing to find, not even for a listing one level up.
    base = Path(tempfile.mkdtemp(prefix="halcyon_task_"))
    root = base / rng.choice(PLACES[task.language])
    used: list[str] = []
    before = config.get_approval_callback()
    try:
        for name, text in task.files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        config.set_approval_callback(lambda _operation, _details: task.allow)
        llm._tools = {t.name: Held(t, root, used) for t in file_tools()}
        llm.address = lambda: Address(form, record["name"], record["lady"])
        llm._options["seed"] = seed
        llm.reset()
        ask = task.ask.format(root=root.as_posix())
        reply = "".join(llm.stream(ask, language=task.language)).strip()
        found = wrong(task, root, reply, used)
        # The rules of the conversations, for a short practical answer; a name or title may be there or not.
        plain = {"kind": "practical", "language": task.language, "form": form, "name": record["name"], "spoken": False, "call": True}
        found += [f for f in faults(plain, reply) if "too long" in f or "offer" in f or "says '" in f or "calls" in f or "empty" in f]
        home = str(PurePosixPath("C:/Users") / rng.choice(("ayse", "mehmet", "deniz", "alex", "sam")) / "Desktop" / root.name)
        record["messages"] = messages_of(llm._history, root, home)
        record["home"] = home
        return record, found
    finally:
        config.set_approval_callback(before)
        shutil.rmtree(base, ignore_errors=True)


def run(llm: Any, path: Path, count: int, dry: int = 15) -> None:  # noqa: ANN401
    end_line(path)
    records = saved(path)
    done = {record["batch"] for record in records if "batch" in record}
    good = sum("messages" in record for record in records)
    number, missed = 0, 0
    while good < count:
        if number not in done:
            for seed in (1, 2):
                record, found = attempt(llm, number, seed)
                if not found:
                    break
            if found:
                record = {"id": f"{number}-0", "kind": record["kind"], "problems": found}
            else:
                record["id"] = f"{number}-0"
            missed = missed + 1 if found else 0
            good += not found
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n" + json.dumps({"batch": number}) + "\n")
            print(f"{good}/{count}  {record['kind']}: {'; '.join(found) or 'kept'}", flush=True)
            if missed >= dry:
                raise SystemExit(f"Stopped: {dry} tasks in a row were not done.")
        number += 1


def report(records: list[dict]) -> str:
    tasks = [record for record in records if "kind" in record]
    good = [record for record in tasks if "messages" in record]
    lines = [f"{len(good)} tasks kept of {len(tasks)}"]
    for key in ("kind", "language", "form"):
        lines.append(f"{key}: " + ", ".join(f"{value} {n}" for value, n in Counter(r[key] for r in good).most_common()))
    lines.append("refused for: " + "; ".join(f"{p} {n}" for p, n in Counter(
        p for r in tasks for p in r.get("problems", [])).most_common(12)))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--model", default=TEACHER)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not args.report:
        run(assistant(args.model), args.out, args.count)
    print(report(saved(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
