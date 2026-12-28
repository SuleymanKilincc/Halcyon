"""
Turn the written examples into lessons: exactly what Halcyon sends its model, and the answer to learn.

    python -m training.lessons --talk talk.jsonl --tasks tasks.jsonl --out lessons.jsonl

A small model learns the words around an answer as well as the answer. If a lesson had no system prompt,
no list of tools and no line with the time, the model would learn to talk in a place where Halcyon never
puts it. So each example is played once more through the real tool loop (core.llm.SpeechLLM) with a client
that returns the recorded words, and what the loop sent is the lesson. When the prompts change, the lessons
are made again from the same examples.

An example is left out when the loop would not have let it happen: when it asked the model once more
because the question needs a tool, or when the answer says that Halcyon cannot know something it could
look up on the web. A lesson like that would teach the small model not to use its tools.

What no program can see, such as a wrong explanation, is found by reading. `--leave-out` names a file with
one lesson on each line, its id and then why it is left out: "explain-16-2: plants give off oxygen by day".
"""

from __future__ import annotations

import argparse
import datetime
import json
import random
import re
import sys
import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from training.talk import saved

MODEL = "mimo-v2.6:9b"
HELD_BACK = 0.05        # of the lessons, to see during training whether it only learns them by heart
USERS = ("ayse", "mehmet", "deniz", "alex", "sam", "zeynep", "emre", "laura")
# "I have no current timetable" is honest without the web. Halcyon has a search tool, and should use it.
LACKS = re.compile(r"güncel (?:\w+ ){0,3}(?:bilg|veri)|erişimim yok|bilgiye sahip değilim|bilemem|bilmiyorum"
                   r"|(?:sitesin|uygulamasın|uygulamaların|haritalar)\w*.{0,40}(?:kontrol|bak|öğren)"
                   r"|don't have (?:access|current|real-time|live)|can't (?:check|see|look up)|check (?:the|your) .{0,30}(?:website|app)\b",
                   re.IGNORECASE)
# "You can find more in a physics textbook": the person asked Halcyon.
ELSEWHERE = re.compile(r"\b(?:find|see|read|learn) (?:out )?more\b.{0,90}\b(?:textbook|book|website|documentation|online)\b"
                       r"|\b(?:detay|ayrıntı)\w*.{0,60}\b(?:kitab|kaynak|kaynağ|site)\w*.{0,20}\b(?:bak|incele)"
                       r"|\bkita(?:bın|pların)(?:a|dan|daki)\b.{0,60}\b(?:bak|incele)", re.IGNORECASE)
# The folder a file task was really made in. On Colab the teacher saw it four times in 400, and used it.
REAL_FOLDER = re.compile(r"halcyon_task")
ASSISTANT = "<|im_start|>assistant\n<think></think>"
END = "<|im_end|>"


class Played:
    """Stands in for the Ollama client: gives the recorded replies one after the other and keeps what was sent."""

    def __init__(self) -> None:
        self.replies: list[dict] = []
        self.sent: list[dict] = []
        self.short = False                      # the loop asked for more than was recorded

    def chat(self, **payload: Any) -> Any:  # noqa: ANN401
        self.sent.append(json.loads(json.dumps({key: payload.get(key) for key in ("messages", "tools")}, default=dict)))
        if not self.replies:
            self.short = True
            return iter([{"message": {"content": "."}}])
        reply = self.replies.pop(0)
        return iter([{"message": {key: reply[key] for key in ("content", "tool_calls") if reply.get(key)} or {"content": ""}}])


class Result:
    """A tool that returns what it returned when the example was recorded."""

    def __init__(self, name: str, results: list[tuple[str, str]]) -> None:
        self.name, self._results = name, results

    def invoke(self, _arguments: dict) -> str:
        name, result = self._results.pop(0)
        if name != self.name:
            raise ValueError(f"{name} was recorded, not {self.name}")
        return result


def assistant(spoken: bool) -> Any:  # noqa: ANN401
    """Halcyon in general mode as the window runs it, typed to or spoken to, with nothing behind it."""
    from core.llm import SPOKEN_TOOL_ROUNDS, TYPED_TOOL_ROUNDS, build_llm
    from core import voice_tools
    from core.memory import Memory, memory_tools
    from core.profiles import PERFORMANCE
    from core.router import ModeController
    from core.voice_tools import environment_statement, get_voice_tools

    memory = Memory(Path(tempfile.mkdtemp(prefix="halcyon_lessons_")) / "memory.db")
    try:
        llm = build_llm(replace(PERFORMANCE, llm_model=MODEL), tools=get_voice_tools(confirmed=True) + memory_tools(memory))
    finally:
        memory.close()
    controller = ModeController(llm, spoken=spoken, installed=lambda: None, capabilities=lambda _model: {"tools"})
    # Halcyon runs on Windows and says so ("PowerShell"). The lessons may be made on Colab.
    real, voice_tools.sys = voice_tools.sys, SimpleNamespace(platform="win32")
    try:
        system = controller._system_for(controller.general, True)
    finally:
        voice_tools.sys = real
    # The folders of this computer are in the prompt. A lesson gets those of a made-up user (see `home_of`).
    here = environment_statement()
    if here not in system:
        raise ValueError("the system prompt no longer holds the environment statement as it is")
    llm.system = system.replace(here, "{environment}")
    llm.max_tool_rounds = SPOKEN_TOOL_ROUNDS if spoken else TYPED_TOOL_ROUNDS
    return llm


def environment(user: str) -> str:
    """The statement about the computer's folders, for a Windows user of that name."""
    import platform

    from core.voice_tools import environment_statement

    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        for name in ("Desktop", "Documents", "Downloads"):
            (home / name).mkdir()
        text = environment_statement(home).replace(home.as_posix(), f"C:/Users/{user}")
    return text.replace(f"Environment: {platform.system()}.", "Environment: Windows.")


def moment(rng: random.Random) -> datetime.datetime:
    """Some time in two years, so that no date is learned."""
    zone = datetime.timezone(datetime.timedelta(hours=3))
    return datetime.datetime(2026, 1, 1, 7, tzinfo=zone) + datetime.timedelta(
        days=rng.randrange(730), minutes=rng.randrange(17 * 60))


def turns_of(record: dict) -> list[dict]:
    if "messages" in record:
        return record["messages"]
    return [{"role": turn["role"], "content": turn["text"]} for turn in record["turns"]]


def lesson(record: dict, assistants: dict[bool, Any]) -> tuple[dict | None, str]:
    """The lesson of one example, or None and why it is left out."""
    from core import llm as llm_module
    from core.address import Address

    rng = random.Random(f"lesson-{record['kind']}-{record['id']}")
    turns = turns_of(record)
    if any(turn["role"] == "assistant" and LACKS.search(turn["content"]) for turn in turns) and "messages" not in record:
        return None, "says it cannot know what it could look up"
    if any(turn["role"] == "assistant" and ELSEWHERE.search(turn["content"]) for turn in turns):
        return None, "sends the user to a book or a website"
    if REAL_FOLDER.search(json.dumps(turns, ensure_ascii=False)):
        return None, "names the folder of the test"
    spoken = record["spoken"]
    if spoken not in assistants:
        assistants[spoken] = assistant(spoken)
    llm = assistants[spoken]
    user = record["home"].split("/")[2] if record.get("home") else rng.choice(USERS)
    client, results = Played(), [(turn["tool_name"], turn["content"]) for turn in turns if turn["role"] == "tool"]
    llm._client = client
    llm._tools = {name: Result(name, results) for name in llm._tools}
    llm.address = lambda: Address(record["form"], record["name"], record["lady"])
    llm.reset()
    when = moment(rng)
    before = llm_module.now_statement
    try:
        for index, turn in enumerate(turns):
            if turn["role"] != "user":
                continue
            replies = []
            for later in turns[index + 1:]:
                if later["role"] == "user":
                    break
                if later["role"] == "assistant":
                    replies.append(later)
            client.replies, sent = list(replies), len(client.sent)
            when += datetime.timedelta(minutes=rng.randrange(1, 4))
            llm_module.now_statement = lambda now=None, at=when: before(at)
            said = "".join(llm.stream(turn["content"], system=llm.system.replace("{environment}", environment(user)),
                                      language=record["language"]))
            if client.short or len(client.sent) - sent != len(replies):
                return None, "the tool loop asked the model once more"
            if said.strip() != replies[-1]["content"].strip():
                return None, "the tool loop changed the answer"
    finally:
        llm_module.now_statement = before
    if results:
        return None, "a recorded tool was not used"
    last = client.sent[-1]
    # Everything the model saw on the way has to be in the last request, or the lesson shows it something else.
    if any(message not in last["messages"] for request in client.sent for message in request["messages"][1:]):
        return None, "an earlier request held something the last one does not"
    return {"id": f"{record['kind']}-{record['id']}", "kind": record["kind"], "language": record["language"],
            "spoken": spoken, "tools": last["tools"],
            "messages": [*last["messages"], {"role": "assistant", "content": turns[-1]["content"]}]}, ""


def in_order(schema: Any) -> Any:  # noqa: ANN401
    """
    A tool's parameters with their fields in the order Ollama writes them: type, items, required, properties,
    description, enum. Compared on 26 December 2026 with what Ollama 0.40 renders for this model.
    """
    if not isinstance(schema, dict):
        return schema
    first = [key for key in ("type", "$defs", "items", "required", "properties", "description", "enum") if key in schema]
    ordered = {key: schema[key] for key in [*first, *(key for key in schema if key not in first)]}
    if isinstance(ordered.get("properties"), dict):
        ordered["properties"] = {name: in_order(value) for name, value in ordered["properties"].items()}
    if "items" in ordered:
        ordered["items"] = in_order(ordered["items"])
    return ordered


def rendered(made: dict, template: str) -> str:
    """The lesson as the text the model reads, by the model's own template (chat_template.jinja)."""
    import jinja2

    env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True, extensions=["jinja2.ext.loopcontrols"])
    env.filters["tojson"] = lambda value, ensure_ascii=False: json.dumps(value, ensure_ascii=ensure_ascii)
    # "generation" only marks the answers for the trainer. `parts` finds them by their own signs.
    plain = re.sub(r"\{%-?\s*(?:end)?generation\s*-?%\}", "", template)
    tools = [{"type": "function", "function": {**tool["function"], "parameters": in_order(tool["function"]["parameters"])}}
             for tool in made["tools"] or []]
    return env.from_string(plain).render(messages=made["messages"], tools=tools, add_generation_prompt=False)


def parts(text: str) -> list[tuple[str, bool]]:
    """The text in pieces, each with whether it is learned: the assistant's own words and the sign that ends them."""
    pieces, at = [], 0
    while (start := text.find(ASSISTANT, at)) >= 0:
        start += len(ASSISTANT)
        end = text.index(END, start) + len(END)
        pieces += [(text[at:start], False), (text[start:end], True)]
        at = end
    return [*pieces, (text[at:], False)] if text[at:] else pieces


def refused_by_reader(path: Path) -> set[str]:
    """The ids of the lessons a reader found wrong."""
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return {line.split(":", 1)[0].strip() for line in lines if line and not line.startswith("#")}


def build(records: list[dict], refused: set[str] = frozenset()) -> tuple[list[dict], Counter]:
    made, left_out, assistants = [], Counter(), {}
    records = [record for record in records if record.get("turns") or record.get("messages")]    # the others were refused
    unknown = refused - {f"{record['kind']}-{record['id']}" for record in records}
    if unknown:
        raise ValueError(f"no example has the id {', '.join(sorted(unknown))}")
    for record in records:
        if f"{record['kind']}-{record['id']}" in refused:
            left_out["a reader found it wrong"] += 1
            continue
        one, why = lesson(record, assistants)
        if one is None:
            left_out[why] += 1
        else:
            one["held_back"] = random.Random(f"held-{one['id'].rsplit('-', 1)[0]}").random() < HELD_BACK
            made.append(one)
    return made, left_out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--talk", type=Path)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--leave-out", type=Path, help="a file with the ids of lessons a reader found wrong")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    records = [record for path in (args.talk, args.tasks) if path for record in saved(path) if "kind" in record]
    made, left_out = build(records, refused_by_reader(args.leave_out) if args.leave_out else frozenset())
    args.out.write_text("".join(json.dumps(one, ensure_ascii=False) + "\n" for one in made), encoding="utf-8")
    print(f"{len(made)} lessons, {sum(one['held_back'] for one in made)} of them held back")
    print("kind: " + ", ".join(f"{kind} {n}" for kind, n in Counter(one["kind"] for one in made).most_common()))
    print("left out: " + ("; ".join(f"{why} {n}" for why, n in left_out.most_common()) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
