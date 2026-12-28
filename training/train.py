"""
Train a LoRA of Halcyon's model on the lessons (training/lessons.py), and merge it into the model.

    python -m training.train --lessons lessons.jsonl --out DIR --trial     # three steps: does it fit, how long?
    python -m training.train --lessons lessons.jsonl --out DIR             # train; run again to go on
    python -m training.train --out DIR --merge MERGED                      # the whole model, for GGUF

Only the assistant's own words are learned; the rest of a lesson (about 3,000 tokens of prompt) is read and
not graded. The scores of all words of the prompt are not even computed: for this vocabulary they would
take several gigabytes for each lesson, and the card has 24.

Not a part of the installed application. It needs torch, transformers 5 and peft, and on a card
flash-linear-attention, without which three of every four layers are worked out word by word.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

from training.lessons import parts, rendered

BASE = "XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B"
REVISION = "4ebd5043501b335f24e4968767f3995ab43e60a4"
# The attention and the feed-forward layers, as the guide for this family has it (unsloth.ai, December 2026).
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def encoded(text: str, tokenizer: Any) -> tuple[list[int], list[int]]:  # noqa: ANN401
    """The tokens of a rendered lesson, and the places of those to be learned."""
    whole = tokenizer(text, return_offsets_mapping=True, add_special_tokens=False)
    spans, at = [], 0
    for piece, learned in parts(text):
        if learned:
            spans.append((at, at + len(piece)))
        at += len(piece)
    places = [i for i, (start, end) in enumerate(whole["offset_mapping"])
              if any(start >= first and end <= last for first, last in spans) and end > start]
    return whole["input_ids"], places


def loss_of(model: Any, ids: list[int], places: list[int]) -> Any:  # noqa: ANN401
    """The mean loss on the learned tokens. Token i is told by what was read up to i - 1."""
    import torch

    device = next(model.parameters()).device
    before = torch.tensor([place - 1 for place in places], device=device)
    wanted = torch.tensor([ids[place] for place in places], device=device)
    logits = model(input_ids=torch.tensor([ids], device=device), logits_to_keep=before, use_cache=False).logits[0]
    return torch.nn.functional.cross_entropy(logits.float(), wanted)


def rate(step: int, steps: int, highest: float) -> float:
    """Up over the first twentieth, then down along a cosine to a tenth."""
    warm = max(1, steps // 20)
    if step < warm:
        return highest * (step + 1) / warm
    done = (step - warm) / max(1, steps - warm)
    return highest * (0.1 + 0.45 * (1 + math.cos(math.pi * done)))


def read(path: Path, template: str, tokenizer: Any, longest: int) -> tuple[list, list, int]:  # noqa: ANN401
    """The lessons to learn, those held back, and how many were too long."""
    learn, held, too_long = [], [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        made = json.loads(line)
        ids, places = encoded(rendered(made, template), tokenizer)
        if len(ids) > longest or not places:
            too_long += 1
            continue
        (held if made["held_back"] else learn).append((ids, places))
    return learn, held, too_long


def train(model: Any, learn: list, held: list, out: Path, *, epochs: int = 2, together: int = 8, highest: float = 1e-4,  # noqa: ANN401
          save_every: int = 25, seed: int = 7) -> list[dict]:
    """Train the LoRA in `model`. What is needed to go on is in `out` after every `save_every` steps."""
    import torch
    from peft import get_peft_model_state_dict, set_peft_model_state_dict

    weights = [p for p in model.parameters() if p.requires_grad]
    adam = torch.optim.AdamW(weights, lr=highest, weight_decay=0.0)
    steps = epochs * math.ceil(len(learn) / together)
    state, log, begin = out / "state.pt", [], 0
    if state.exists():
        kept = torch.load(state, map_location="cpu", weights_only=True)
        if kept["steps"] != steps:
            raise SystemExit(f"{state} is of a run with {kept['steps']} steps, this one has {steps}: use another folder.")
        set_peft_model_state_dict(model, kept["lora"])
        adam.load_state_dict(kept["adam"])
        begin, log = kept["step"], kept["log"]
        print(f"Going on from step {begin}", flush=True)

    def held_back() -> float | None:
        if not held:
            return None
        model.eval()
        with torch.no_grad():
            value = sum(loss_of(model, *one).item() for one in held) / len(held)
        model.train()
        return round(value, 4)

    def keep(step: int) -> None:
        out.mkdir(parents=True, exist_ok=True)
        fresh = state.with_suffix(".new")           # a run stopped while writing keeps the last whole state
        torch.save({"steps": steps, "step": step, "log": log, "adam": adam.state_dict(),
                    "lora": get_peft_model_state_dict(model)}, fresh)
        fresh.replace(state)

    if not begin:
        log.append({"step": 0, "held_back": held_back()})
        print(log[-1], flush=True)
    model.train()
    per_epoch = steps // epochs
    for step in range(begin, steps):
        order = list(range(len(learn)))
        random.Random(seed + step // per_epoch).shuffle(order)
        chosen = [learn[i] for i in order[step % per_epoch * together:][:together]]
        started, total, words = time.time(), 0.0, sum(len(places) for _, places in chosen)
        for ids, places in chosen:
            part = loss_of(model, ids, places) * len(places) / words      # every learned word counts the same
            part.backward()
            total += part.item()
        torch.nn.utils.clip_grad_norm_(weights, 1.0)
        for group in adam.param_groups:
            group["lr"] = rate(step, steps, highest)
        adam.step()
        adam.zero_grad(set_to_none=True)
        log.append({"step": step + 1, "loss": round(total, 4), "seconds": round(time.time() - started, 1)})
        if (step + 1) % per_epoch == 0:
            log[-1]["held_back"] = held_back()
            model.save_pretrained(out / f"epoch{(step + 1) // per_epoch}")
        print(f"{step + 1}/{steps}  {log[-1]}", flush=True)
        if (step + 1) % save_every == 0 or step + 1 == steps:
            keep(step + 1)
    (out / "log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    return log


def longest_of(learn: list, count: int) -> list:
    """The longest lessons: what fits with them fits with all."""
    return sorted(learn, key=lambda one: len(one[0]), reverse=True)[:count]


def hours(seconds: float, tokens: int, learn: list, held: list, epochs: int) -> float:
    """How long the whole training takes, from the time some tokens took. Reading held-back ones counts as much."""
    return seconds / tokens * (epochs * sum(len(ids) for ids, _ in learn)
                               + (epochs + 1) * sum(len(ids) for ids, _ in held)) / 3600


def trial(model: Any, learn: list, held: list, epochs: int, together: int = 8) -> None:  # noqa: ANN401
    """Three steps with the longest lessons, in a folder that is thrown away: the memory they take, and the time."""
    import tempfile

    import torch

    chosen = longest_of(learn, 3 * together)
    with tempfile.TemporaryDirectory() as folder:
        log = train(model, chosen, held[:4], Path(folder), epochs=1, together=together, save_every=1)
    later = log[2:]                                 # the first step also gets the card ready
    tokens = sum(len(ids) for ids, _ in chosen) * len(later) / (len(log) - 1)
    print(f"Longest lesson: {len(chosen[0][0])} tokens")
    if torch.cuda.is_available():
        used, there = torch.cuda.max_memory_reserved(), torch.cuda.get_device_properties(0).total_memory
        print(f"Memory: {used / 2**30:.1f} of {there / 2**30:.1f} GiB")
    print(f"The whole training: about {hours(sum(one['seconds'] for one in later), tokens, learn, held, epochs):.1f} hours")


def with_lora(model: Any, rank: int = 16) -> Any:  # noqa: ANN401
    from peft import LoraConfig, get_peft_model

    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    return get_peft_model(model, LoraConfig(r=rank, lora_alpha=rank, lora_dropout=0.0, target_modules=TARGETS,
                                            task_type="CAUSAL_LM"))


def base(where: str) -> Any:  # noqa: ANN401
    """The model without its eyes: the lessons are text, and the memory is needed."""
    import torch
    from transformers import Qwen3_5ForCausalLM

    return Qwen3_5ForCausalLM.from_pretrained(BASE, revision=REVISION, dtype=torch.bfloat16, device_map=where)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lessons", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--longest", type=int, default=6000, help="lessons with more tokens are left out")
    parser.add_argument("--trial", action="store_true", help="only three steps, to see whether it fits and how long it takes")
    parser.add_argument("--merge", type=Path, help="write the whole model with the LoRA in it to this folder")
    parser.add_argument("--epoch", type=int, help="the epoch to merge (the last one)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from huggingface_hub import hf_hub_download
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(BASE, revision=REVISION)
    if args.merge:
        from peft import PeftModel

        done = sorted(args.out.glob("epoch*"), key=lambda path: int(path.name[5:]))
        if not done:
            raise SystemExit(f"No trained epoch in {args.out}.")
        chosen = args.out / f"epoch{args.epoch}" if args.epoch else done[-1]
        print(f"Merging {chosen}", flush=True)
        PeftModel.from_pretrained(base("cpu"), chosen).merge_and_unload().save_pretrained(args.merge)
        tokenizer.save_pretrained(args.merge)
        return 0
    if args.lessons is None:
        parser.error("--lessons is needed for training")
    template = Path(hf_hub_download(BASE, "chat_template.jinja", revision=REVISION)).read_text(encoding="utf-8")
    learn, held, too_long = read(args.lessons, template, tokenizer, args.longest)
    print(f"{len(learn)} lessons to learn, {len(held)} held back, {too_long} too long; "
          f"{sum(len(places) for _, places in learn)} words to learn", flush=True)
    model = with_lora(base("cuda"))
    if args.trial:
        trial(model, learn, held, args.epochs)
    else:
        train(model, learn, held, args.out, epochs=args.epochs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
