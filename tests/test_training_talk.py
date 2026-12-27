"""Tests for the training conversations (training/talk.py), with a teacher that answers from a script."""

import json
from types import SimpleNamespace

import pytest

from bench.turkish_eval import load
from training import talk


def record(**more):
    return {"id": "0-0", "kind": "small talk", "language": "tr", "topic": "coffee", "person": "a cook", "manner": "",
            "spoken": False, "form": "plain", "name": "", "lady": False, "call": False,
            "turns": [{"role": "user", "text": "Kahvem yine soğumuş."}], "problems": [], **more}


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_no_question_of_the_exams_can_be_trained_on(lang):
    for question in load(lang):
        assert talk.near_exam(question.text), question.text
        assert talk.near_exam(question.text.upper() if lang == "en" else question.text + " ya"), question.text


@pytest.mark.parametrize("said", ["Otobüsü iki dakikayla kaçırdım, yarım saat bekleyeceğim.", "Kiracımla anlaşamıyoruz.",
                                  "The landlord raised the rent again.", "Çamaşır makinesi su akıtıyor, ne yapmalıyım?"])
def test_an_ordinary_message_is_not_taken_for_an_exam_question(said):
    assert not talk.near_exam(said)


@pytest.mark.parametrize("more, answer, problem", [
    ({}, "Soğuk kahve de içiliyor ama tadı başka, haklısınız.", None),
    ({}, "Yenisini yapabilirsin.", "it says 'sen'"),
    ({"form": "casual"}, "Yenisini yapabilirsiniz.", "it says 'siz'"),
    ({}, "Yazık olmuş efendim.", "it calls somebody"),
    ({"form": "formal", "call": True}, "Yazık olmuş efendim.", None),
    ({"form": "formal"}, "Yazık olmuş efendim.", "which was not wanted"),
    ({"form": "name", "name": "Elif"}, "Yazık olmuş Elif.", "which was not wanted"),
    ({"form": "name", "name": "Elif", "call": True}, "Yazık olmuş Elif.", None),
    ({"form": "name", "name": "Elif", "call": True}, "Kazağı katla, Elif, sonra kaldır.", "middle of a sentence"),
    ({"form": "name", "name": "Elif", "call": True}, "Elif, tebrikler.", None),
    ({"kind": "bad news", "offer": True, "turns": [{"role": "user", "text": "Dedem vefat etti."}]},
     "Başınız sağ olsun. İsterseniz konuşalım, buradayım.", None),
    ({}, "Bir. İki oldu. Üç oldu. Dört oldu. Beş oldu.", "too long"),
    ({}, "Yazık olmuş. İsterseniz yenisini tarif edeyim.", "ends with an offer"),
    ({}, "**Yazık** olmuş.", "bold"),
    ({}, "Gerçekten can sıkıcı.", "worn phrase"),
    ({}, "Fırın için [Kısayol] kullanabilirsiniz.", "a gap"),
    ({"kind": "writing"}, "Mesajını hazırladım.\n\nMerhaba Ali Bey.", "about the text"),
    ({"kind": "writing", "form": "formal"}, "Mutluluklar dilerim efendim.", "it calls somebody"),
    ({"kind": "writing", "form": "name", "name": "Elif"}, "Sevgili Elif, geçmiş olsun.", "addressed to the user"),
    ({"kind": "writing", "form": "name", "name": "Elif"}, "Ali Hocam, yarın gelemiyorum.\nElif", None),
    ({"kind": "writing"}, "Canım, sen iyileşince görüşebilirsin herkesle.", None),
])
def test_what_a_program_can_find_wrong(more, answer, problem):
    found = talk.faults(record(**more), answer)
    assert (not found) if problem is None else any(problem in f for f in found), found


class Script:
    """Answers each kind of request the way the teacher would; `bad` answers come first."""

    def __init__(self, bad=(), score=5):
        self.bad, self.score, self.asked, self.batch = list(bad), score, [], 0

    def ask(self, prompt, seed, temperature=0.9, json_only=False, most=500):
        self.asked.append(prompt)
        if '"messages"' in prompt:
            self.batch += 1
            return json.dumps({"messages": [f"{self.batch}a{i} {self.batch}b{i} {self.batch}c{i} aldım" for i in range(8)]})
        if '"score"' in prompt:
            return json.dumps({"score": self.score, "problem": "" if self.score > 3 else "odd"})
        if "message the person would say next" in prompt:
            return "Tamam, peki sonra?"
        return self.bad.pop(0) if self.bad else self.good()

    def good(self):
        return "Güzel."


class Varied(Script):
    """Never begins twice the same way."""

    def good(self):
        return f"Kelime{len(self.asked)} güzel."


def test_a_refused_answer_is_written_again_with_its_fault_named():
    teacher = Script(bad=["Yenisini yapabilirsin."])
    answer, problems = talk.written(teacher, record(), 1)
    assert answer == "Güzel." and any("'sen'" in problem for problem in problems)
    assert "An earlier try was refused: " in teacher.asked[1] and "it says 'sen'" in teacher.asked[1]


def test_no_opening_becomes_a_habit():
    openings = talk.Openings()
    for n in range(3):
        assert not openings.worn("Soğuk kahve.", "tr")
        openings.add("Soğuk kahve.", "tr")
    assert openings.worn("Soğuk kahve de olur.", "tr") and not openings.worn("Soğuk hava.", "tr")
    for n in range(200):
        openings.add(f"Kelime{n} geldi.", "tr")
    assert not openings.worn("Soğuk kahve.", "tr")


def test_an_answer_the_reader_dislikes_twice_is_dropped():
    answer, problems = talk.written(Script(score=2), record(), 1)
    assert answer is None and problems == ["odd"] * 3


def test_a_teacher_that_gives_nothing_usable_does_not_run_for_ever(tmp_path):
    with pytest.raises(SystemExit, match="nothing was kept"):
        talk.run(Script(score=1), tmp_path / "talk.jsonl", 5)


def test_a_run_goes_on_where_it_was_stopped(tmp_path):
    path = tmp_path / "talk.jsonl"
    talk.run(Varied(), path, 6)
    first = talk.saved(path)
    path.write_text(path.read_text(encoding="utf-8") + '{"id": "99-0", "turns": [{}]}\n{"id": "99', encoding="utf-8")
    assert talk.saved(path) == first                          # half a batch and half a line count for nothing
    teacher = Varied()
    teacher.batch = 50
    talk.run(teacher, path, 12, jobs=3)
    records = talk.saved(path)
    ids = [r["id"] for r in records if "id" in r]
    assert len(ids) == len(set(ids)) and sum(bool(r.get("turns")) for r in records) >= 12
    good = [r for r in records if r.get("turns")]
    assert all(r["turns"][-1]["role"] == "assistant" or len(r["turns"]) % 2 for r in good)
    assert "conversations kept" in talk.report(records)


def test_the_first_record_after_a_half_line_is_not_lost(tmp_path):
    path = tmp_path / "talk.jsonl"
    path.write_text('{"id": "99', encoding="utf-8")
    talk.run(Varied(), path, 6)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == '{"id": "99' and len(talk.saved(path)) == len(lines) - 1
    assert talk.saved(path)[0]["id"] == "0-0"
    talk.end_line(path)
    assert path.read_text(encoding="utf-8").splitlines() == lines     # a whole line is left as it is


@pytest.mark.parametrize("language, said, answer, fits", [
    ("tr", ["Babam vefat etti."], "Başınız sağ olsun. Buradayım.", True),
    ("tr", ["maçta son dakika golü yedik"], "Son dakika golü ağır gelir. Buradayım.", False),
    ("tr", ["Dün dedemi kaybettik."], "Başınız sağ olsun. Buradayım.", True),
    ("tr", ["maçı kaybettik"], "Olur böyle. Buradayım.", False),
    ("tr", ["Babam vefat etti.", "Teşekkürler."], "Buradayım.", False),            # said already
    ("en", ["my uncle passed away"], "He mattered to you. I\u2019m here.", True),
    ("en", ["the wifi is acting up"], "Restart the router. I am here.", False),
])
def test_i_am_here_is_kept_for_a_loss(language, said, answer, fits):
    turns = [{"role": "user", "text": said[0]}]
    for message in said[1:]:
        turns += [{"role": "assistant", "text": "Buradayım."}, {"role": "user", "text": message}]
    record = {"kind": "bad news", "language": language, "spoken": False, "form": "plain", "name": "", "lady": False,
              "turns": turns}
    assert any("it is here" in fault for fault in talk.faults(record, answer)) is not fits



@pytest.mark.parametrize("language, answer, bare", [
    ("tr", "Başın sağ olsun. Buradayım.", True), ("tr", "Başın sağ olsun. Ne zaman ihtiyacın olursa buradayım.", False),
    ("en", "I'm so sorry. I'm here.", True), ("en", "He mattered to you. I'm here whenever you need me.", False)])
def test_a_bare_i_am_here_is_written_again(language, answer, bare):
    said = "Dedem vefat etti." if language == "tr" else "my uncle passed away"
    record = {"kind": "bad news", "language": language, "spoken": False, "form": "casual", "name": "", "lady": False,
              "turns": [{"role": "user", "text": said}]}
    assert any("bare" in fault for fault in talk.faults(record, answer)) is bare


def test_a_message_that_makes_no_sense_is_left_out():
    class Careful(Script):
        def ask(self, prompt, *args, **more):
            return '{"senseless": [1, "3"]}' if '"senseless"' in prompt else super().ask(prompt, *args, **more)

    setting = {"kind": "small talk", "language": "tr", "topic": "x", "person": "y", "manner": "z"}
    assert [m.split()[0] for m in talk.messages(Careful(), 1, setting, 8)] == ["1a1", "1a3", "1a4", "1a5", "1a6", "1a7"]
    assert len(talk.messages(Script(), 1, setting, 8)) == 8          # an answer that is no list leaves all in


@pytest.mark.parametrize("kind, kept", [("explain", False), ("small talk", True)])
def test_an_answer_that_may_be_untrue_is_not_kept(kind, kept):
    class Doubting(Script):
        def ask(self, prompt, *args, **more):
            return '{"wrong": true, "what": "salt"}' if '"wrong"' in prompt else super().ask(prompt, *args, **more)

    record = {"id": "1-0", "kind": kind, "language": "tr", "topic": "x", "spoken": False, "form": "plain", "name": "", "lady": False,
              "call": False, "turns": [{"role": "user", "text": "Neden?"}]}
    answer, problems = talk.written(Doubting(), record, 1)
    assert (answer is not None) is kept and any("untrue: salt" in p for p in problems) is not kept


@pytest.mark.parametrize("kind, said, answer, fits", [
    ("small talk", "trafik felçti resmen", "Navigasyonla başka bir yol deneyebilirsin.", False),
    ("small talk", "Trafik yine kilitlenmiş.", "En mantıklısı navigasyondan başka bir yola bakmak.", False),
    ("small talk", "trafik felçti resmen", "O yolda yürüyen bile senden önce varır.", True),
    ("small talk", "trafikten nasıl kurtulurum", "Yarım saat erken çıkabilirsin.", True),
    ("bad news", "cüzdanımı kaybettim", "Kartlarını hemen kapattırabilirsin.", True)])
def test_who_only_tells_something_gets_no_advice(kind, said, answer, fits):
    record = {"kind": kind, "language": "tr", "spoken": False, "form": "casual", "name": "", "lady": False,
              "turns": [{"role": "user", "text": said}]}
    assert any("advice" in fault for fault in talk.faults(record, answer)) is not fits


def test_an_offer_is_the_exception_after_bad_news():
    record = {"kind": "bad news", "language": "tr", "spoken": False, "form": "casual", "name": "", "lady": False,
              "turns": [{"role": "user", "text": "Yine işleri üstüme yıktı."}]}
    offer = "Bu kadarı haksızlık. İstersen birlikte bir liste yapalım."
    assert "it ends with an offer" in talk.faults(record, offer)
    assert "it ends with an offer" not in talk.faults({**record, "offer": True}, offer)


def test_no_turn_of_phrase_becomes_a_habit():
    openings = talk.Openings()
    for start in ("Bu", "Şu"):
        assert not openings.fond(f"{start} insanın içini rahatlatır.", "tr")
        openings.add(f"{start} insanın içini rahatlatır.", "tr")
    assert openings.fond("Yol insanı yorar.", "tr") == "insanın..."
    assert not openings.fond("Yol yorucu.", "tr") and not openings.fond("İnsanlar bekliyor.", "tr")


@pytest.mark.parametrize("asked, answer, wrong", [
    ("Müşteriye gecikme mesajı yaz.", "Merhaba [Adı], paketini sana ulaştıracağız.", True),
    ("Müşteriye gecikme mesajı yaz.", "Merhaba [Adı], paketinizi size ulaştıracağız.", False),
    ("Kardeşime mesaj yaz.", "Merhaba, paketini sana ulaştıracağım.", False)])
def test_a_customer_is_not_called_sen(asked, answer, wrong):
    faults = talk.faults(record(kind="writing", form="casual", turns=[{"role": "user", "text": asked}]), answer)
    assert ("it says 'sen' to a customer" in faults) is wrong


@pytest.mark.parametrize("answer, form, stiff", [
    ("It is a lot to carry. That is hard.", "casual", True), ("It's a lot to carry. That is hard.", "casual", False),
    ("It is a lot to carry. That is hard.", "formal", False), ("Paid off at last. That is good.", "casual", False)])
def test_english_talk_has_contractions(answer, form, stiff):
    faults = talk.faults(record(language="en", form=form, turns=[{"role": "user", "text": "I paid off my loan."}]), answer)
    assert any("stiff" in fault for fault in faults) is stiff


def test_both_languages_get_their_share():
    english = sum(talk.plan(n)["language"] == "en" for n in range(2000)) / 2000
    assert abs(english - talk.ENGLISH_SHARE) < 0.04


@pytest.mark.parametrize("language, answer, wrong", [
    ("en", "Sayın [Adı], iade işlemi için bir talep aldık. Saygılarımla", True),
    ("en", "Dear [Name], your refund is on its way.", False),
    ("tr", "Dear [Name], your refund is on its way and you have it soon.", True),
    ("tr", "Merhaba [Adı] Bey, iadeniz için bir talep aldık.", False)])
def test_a_reply_in_the_other_language_is_refused(language, answer, wrong):
    faults = talk.faults(record(kind="writing", language=language, turns=[{"role": "user", "text": "x"}]), answer)
    assert any("it is not in" in fault for fault in faults) is wrong


def test_the_beginning_of_an_answer_keeps_its_contraction():
    assert talk.Openings.first("It's a good day.", "en") == "it's a"


@pytest.mark.parametrize("said, asked_for", [("Dedem vefat etti.", True), ("Cüzdanımı kaybettim.", False)])
def test_the_writer_hears_of_being_there_only_after_a_loss(said, asked_for):
    teacher = Script()
    talk.written(teacher, record(kind="bad news", form="plain", turns=[{"role": "user", "text": said}]), 1)
    assert ("ihtiyacınız olursa buradayım" in teacher.asked[0]) is asked_for
    assert ("Do not say that you are here" in teacher.asked[0]) is not asked_for
    assert ("neither a cliché" in teacher.asked[1]) is asked_for
    assert "ihtiyacın " not in teacher.asked[0] + teacher.asked[1]          # the reader blamed the reply for it


class Client:
    """Ollama's client: raises the errors it is given, then answers."""

    def __init__(self, *errors):
        self.errors, self.options = list(errors), []

    def chat(self, **request):
        self.options.append(request["options"])
        if self.errors:
            raise self.errors.pop(0)
        return SimpleNamespace(message=SimpleNamespace(content=" Güzel. "))


def teacher_with(*messages):
    teacher = object.__new__(talk.Teacher)
    teacher.model, teacher._error, teacher._client = "m", RuntimeError, Client(*map(RuntimeError, messages))
    return teacher


LOOPED = "prediction aborted, token repeat limit reached (status code: 500)"


def test_a_reply_that_went_round_in_circles_is_asked_for_again():
    teacher = teacher_with(LOOPED)
    assert teacher.ask("p", seed=7, temperature=0.0) == "Güzel."
    first, second = teacher._client.options
    assert first["seed"] != second["seed"] and first["temperature"] == 0.0 < second["temperature"]


def test_a_reply_that_never_ends_well_is_empty_and_does_not_stop_the_run():
    assert teacher_with(LOOPED, LOOPED, LOOPED).ask("p", seed=7) == ""


def test_any_other_error_of_ollama_is_not_hidden():
    with pytest.raises(RuntimeError, match="not found"):
        teacher_with("model not found").ask("p", seed=7)
