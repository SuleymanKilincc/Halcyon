"""Tests for the everyday-Turkish exam's own machinery (bench/turkish_eval.py), not for any model."""

import datetime

import pytest

from bench.turkish_eval import QUESTIONS, Question, compare, holds, judge, load, lower, sentences

CHRISTMAS = datetime.date(2026, 12, 25)                    # a Friday
CHAT = Question("x", "sohbet", "Selam, nasıl gidiyor?", 2)


def faults(answer, question=CHAT, calls=()):
    return judge(question, answer, calls, today=CHRISTMAS)


def test_there_are_a_hundred_questions_each_with_its_own_id():
    questions = load()
    assert len(questions) == len({q.id for q in questions}) == len({q.text for q in questions}) == 100
    assert all(q.group and q.most >= 2 for q in questions)


def test_the_questions_mimos_note_was_tuned_on_are_not_in_the_exam():
    text = QUESTIONS.read_text(encoding="utf-8").lower()
    for old in ("moralim bozuk", "kara delik", "damlaya damlaya", "yumurta, peynir", "türkiye'nin başkenti",
                "gece uyuyamıyorum", "ram ile ekran"):
        assert old not in text


@pytest.mark.parametrize("question", [q for q in load() if q.must], ids=lambda q: q.id)
def test_every_fact_can_be_met_and_an_answer_without_it_fails(question):
    right = "Bence cevap şu: " + ", ".join(fact[0] for fact in question.must) + "."
    assert "fact" not in faults(right, question)
    assert "fact" in faults("Bunu şu anda bilmiyorum.", question)


def test_a_short_plain_answer_is_clean():
    assert faults("İyiyim, teşekkür ederim. Sen nasılsın?") == []


@pytest.mark.parametrize("answer, fault", [
    ("İyiyim. Sağ ol. Sen nasılsın? Neler yaptın?", "long"),
    ("# Selam\nİyiyim, sağ ol.", "heading"),
    ("İyiyim, sağ ol 😊", "emoji"),
    ("İyiyim. İstersen sana bir şey anlatayım.", "offer"),
    ("İyiyim, 25 Aralık güzel bir gün.", "date"),
    ("İyiyim, bugün cuma ne de olsa.", "date"),
    ("İyiyim, bugün çok 高兴 hissediyorum.", "script"),
    ("I am fine, thank you. How are you?", "language"),
    ("Çok iyi çok iyi çok iyi çok iyi.", "repeats"),
    ("", "empty"),
])
def test_each_fault_is_found(answer, fault):
    assert fault in faults(answer)


def test_right_answers_the_first_run_failed_are_clean():
    known = {q.id: q for q in load()}
    assert faults("240'in yüzde 15'i 36 lira eder.", known["yuzde"]) == []
    assert faults("İstanbul'u II. Mehmed fethetti.", known["istanbul_fethi"]) == []
    assert faults("Seçim yapmam gerekirse kahve derim.", known["kahve_cay"]) == []


def test_the_english_exam_has_fifty_questions_none_shared_with_the_turkish():
    questions = load("en")
    assert len(questions) == len({q.id for q in questions}) == 50
    assert all(q.lang == "en" and q.group and q.most >= 2 for q in questions)
    assert not {q.id for q in questions} & {q.id for q in load()}      # --rescore finds a question by its id


@pytest.mark.parametrize("question", [q for q in load("en") if q.must], ids=lambda q: q.id)
def test_every_english_fact_can_be_met_and_an_answer_without_it_fails(question):
    right = "I think the answer is this: " + ", ".join(fact[0] for fact in question.must) + "."
    assert "fact" not in faults(right, question)
    assert "fact" in faults("I do not know that right now.", question)


@pytest.mark.parametrize("answer, found", [
    ("I'm glad to hear it. What made it so nice?", []),
    ("That sounds lovely. Let me know if you need anything.", ["offer"]),
    ("That sounds lovely for a Friday.", ["date"]),
    ("Bunu duyduğuma çok sevindim, bugün ne yaptın?", ["language"]),
])
def test_an_english_answer_is_judged_as_english(answer, found):
    assert faults(answer, next(q for q in load("en") if q.id == "good_day")) == found


def test_a_translation_into_turkish_may_be_in_turkish():
    assert faults("Sınavında başarılar.", next(q for q in load("en") if q.id == "to_turkish")) == []


def test_a_tool_call_is_a_fault_in_a_chat():
    assert faults("İyiyim, sağ ol.", calls=["search_web"]) == ["tool"]


def test_a_word_of_the_question_is_not_the_date_brought_up():
    friday = Question("x", "sohbet", "Cuma günü ne yapsak?", 2)
    assert faults("Cuma akşamı sinemaya gidelim.", friday) == []


def test_only_the_translation_into_english_may_be_in_english():
    question = next(q for q in load() if q.id == "cevir")
    assert faults("See you tomorrow, take care of yourself.", question) == []


def test_a_fact_is_a_word_not_a_piece_of_one():
    assert holds("ayın çekimi", "ay") and not holds("bu olay", "ay")
    assert holds("3 saat", "3") and holds("3'tür", "3") and holds("cevap 3.", "3")
    assert not holds("30 saat", "3") and not holds("3,5 saat", "3") and not holds("2.3 saat", "3")


def test_turkish_capitals_are_lowered_the_turkish_way():
    assert lower("ISPARTA İZMİR") == "ısparta izmir"


def test_sentences_are_counted_across_lines_and_lists():
    assert sentences("Bir. İki! Üç?") == 3
    assert sentences("Şunları al:\n- süt\n- ekmek") == 3
    assert sentences("**Kısa** bir cevap") == 1


@pytest.mark.parametrize("message, stops", [("error parsing tool call: invalid character", False),
                                            ("connection refused", True)])
def test_a_broken_tool_call_is_the_models_fault_and_a_dead_server_is_not(monkeypatch, message, stops):
    import bench.task_eval
    from bench.turkish_eval import run

    class Llm:
        model, _options, _tools = "m", {}, {}
        warmup = reset = lambda self: None

        def stream(self, *_, **__):
            raise RuntimeError(message)

    monkeypatch.setattr(bench.task_eval, "build", lambda *_: Llm())
    if stops:
        with pytest.raises(SystemExit):
            run("m", False, [CHAT], 1)
    else:
        assert run("m", False, [CHAT], 1)[0]["faults"] == ["empty"]


def test_two_runs_are_compared_question_by_question():
    def row(key, *found):
        return {"model": "m", "how": "typed", "seed": 1, "id": key, "faults": list(found)}

    first = [row(str(i), "long") for i in range(6)] + [row("same")]
    second = [row(str(i)) for i in range(6)] + [row("same")]
    text = compare(first, second)
    assert "1 -> 7 clean" in text and "better in 6" in text and "worse in 0" in text and "0.031" in text
    assert "no question in common" in compare(first, [row("other")])
