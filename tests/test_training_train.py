"""Tests for what can be checked of the training program (training/train.py) without a model."""

import json
import re

from test_training_lessons import TEMPLATE

from training import lessons, train


def by_words(text, return_offsets_mapping, add_special_tokens):
    """A stand-in for the tokenizer: signs, words and single marks, with their places in the text."""
    assert return_offsets_mapping and not add_special_tokens
    found = list(re.finditer(r"<\|?[\w/]+\|?>|\w+|\s+|.", text))
    return {"input_ids": list(range(len(found))), "offset_mapping": [m.span() for m in found]}


def made(answers, held_back=False):
    messages = [{"role": "system", "content": "Rules."}]
    for answer in answers:
        messages += [{"role": "user", "content": "Merhaba dünya"}, {"role": "assistant", "content": answer}]
    return {"messages": messages, "tools": [], "held_back": held_back}


def test_the_learned_words_are_the_answers_and_their_end():
    text = lessons.rendered(made(["Selam sana.", "Peki."]), TEMPLATE)
    ids, places = train.encoded(text, by_words)
    spans = by_words(text, True, False)["offset_mapping"]
    assert "".join(text[slice(*spans[i])] for i in places) == "Selam sana.<|im_end|>Peki.<|im_end|>"
    assert min(places) > 0 and len(ids) > len(places)


def test_held_back_and_long_lessons_are_kept_apart(tmp_path):
    path = tmp_path / "lessons.jsonl"
    rows = [made(["Kısa."]), made(["Kısa."], held_back=True), made(["uzun " * 200])]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    learn, held, too_long = train.read(path, TEMPLATE, by_words, longest=100)
    assert (len(learn), len(held), too_long) == (1, 1, 1)


def test_the_rate_rises_then_falls_to_a_tenth():
    rates = [train.rate(step, 200, 1e-4) for step in range(200)]
    top = rates.index(max(rates))
    assert rates[:top + 1] == sorted(rates[:top + 1]) and rates[top:] == sorted(rates[top:], reverse=True)
    assert max(rates) == 1e-4 and 1e-5 <= rates[-1] < 1.1e-5 and rates[0] > 0
    assert train.rate(0, 1, 1e-4) > 0
