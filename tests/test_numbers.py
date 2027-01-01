"""voice/numbers.py: what a voice that reads letters is given instead of digits."""

import pytest

from voice.numbers import cardinal, ordinal, spell_numbers


@pytest.mark.parametrize(("number", "tr", "en"), [
    (0, "sıfır", "zero"),
    (11, "on bir", "eleven"),
    (100, "yüz", "one hundred"),
    (1000, "bin", "one thousand"),
    (1250, "bin iki yüz elli", "one thousand two hundred fifty"),
    (21_001, "yirmi bir bin bir", "twenty-one thousand one"),
    (1_000_000, "bir milyon", "one million"),
    (-40, "eksi kırk", "minus forty"),
])
def test_cardinal(number, tr, en):
    assert cardinal(number, "tr") == tr
    assert cardinal(number, "en") == en


@pytest.mark.parametrize(("number", "tr", "en"), [
    (1, "birinci", "first"), (3, "üçüncü", "third"), (12, "on ikinci", "twelfth"), (20, "yirminci", "twentieth"),
    (22, "yirmi ikinci", "twenty-second"), (100, "yüzüncü", "one hundredth"),
])
def test_ordinal(number, tr, en):
    assert ordinal(number, "tr") == tr
    assert ordinal(number, "en") == en


@pytest.mark.parametrize(("written", "said"), [
    ("Kuzey sensörü saat 10:00'da −40 °C yazmış, diğerleri 22 °C civarında.",
     "Kuzey sensörü saat onda eksi kırk derece yazmış, diğerleri yirmi iki derece civarında."),
    ("Nemi %180 göstermiş.", "Nemi yüzde yüz seksen göstermiş."),
    ("%50'si doldu.", "yüzde ellisi doldu."),
    ("Toplam 1.250,50 TL tuttu.", "Toplam bin iki yüz elli lira elli kuruş tuttu."),
    ("Fiyatı $20.", "Fiyatı yirmi dolar."),
    ("Dosya 3.5 GB.", "Dosya üç nokta beş gigabayt."),
    ("Bellek 8 GB'ı geçti.", "Bellek sekiz gigabaytı geçti."),
    ("Sulama cuma günü saat 07:30'da.", "Sulama cuma günü saat yedi otuzda."),
    ("Saat 07:30'ta gel.", "Saat yedi buçukta gel."),
    ("Saat 09:05.", "Saat dokuz sıfır beş."),
    ("15 Ekim 2026'da buluşalım.", "on beş Ekim iki bin yirmi altıda buluşalım."),
    ("Son gün 31.12.2026.", "Son gün otuz bir Aralık iki bin yirmi altı."),
    ("Sürüm 0.4.1 hazır.", "Sürüm sıfır nokta dört nokta bir hazır."),
    ("Python 3.15 çıktı.", "Python üç nokta on beş çıktı."),
    ("Oran 0,05 oldu.", "Oran sıfır virgül sıfır beş oldu."),
    ("Listede 2. sırada.", "Listede ikinci sırada."),
    ("Toplam 5. Sonra bitti.", "Toplam beş. Sonra bitti."),
    ("5-10 dakika sürer.", "beş ila on dakika sürer."),
    ("Numara 0532.", "Numara sıfır beş üç iki."),
    ("Kart RTX4060.", "Kart RTX dört bin altmış."),
    ("Toplam 1.000.000,5 oldu.", "Toplam bir milyon virgül beş oldu."),
])
def test_turkish(written, said):
    assert spell_numbers(written, "tr") == said


@pytest.mark.parametrize(("written", "said"), [
    ("The meeting is on 15 October 2026 at 14:30.", "The meeting is on fifteen October twenty twenty-six at fourteen thirty."),
    ("It starts at 10:00.", "It starts at ten o'clock."),
    ("It costs $1,250.50.", "It costs one thousand two hundred fifty dollars fifty cents."),
    ("It needs 3.15 GB.", "It needs three point one five gigabytes."),
    ("At 22 °C with 85% humidity.", "At twenty-two degrees Celsius with eighty-five percent humidity."),
    ("Version 0.4.1 is out.", "Version zero point four point one is out."),
    ("There are 1234 lines.", "There are one thousand two hundred thirty-four lines."),
    ("The 2nd one, due 2026-12-31.", "The second one, due December thirty-first, twenty twenty-six."),
    ("It fell to -5.", "It fell to minus five."),
    ("Wait 5-10 minutes.", "Wait five to ten minutes."),
])
def test_english(written, said):
    assert spell_numbers(written, "en") == said


def test_text_without_digits_is_left_alone():
    assert spell_numbers("Merhaba, m ve g harfleri - kalır.", "tr") == "Merhaba, m ve g harfleri - kalır."


def test_no_digit_is_left_over():
    for text in ("v2 RTX4060 A4 3x5 1/2 192.168.1.10 +90 555 12:75 99999999999999999", "H2O 7/24 1.000.000,5 %3,5 €5"):
        for language in ("tr", "en"):
            said = spell_numbers(text, language)
            assert not any(character.isdigit() for character in said), said


@pytest.mark.parametrize(("written", "language", "said"), [      # all found in review
    ("It is -$5.", "en", "It is minus five dollars."), ("It is $-5.", "en", "It is minus five dollars."),
    ("Bakiye -₺20,50.", "tr", "Bakiye eksi yirmi lira elli kuruş."), ("Bakiye $-5.", "tr", "Bakiye eksi beş dolar."),
    ("It costs $5-$10.", "en", "It costs five dollars to ten dollars."),
    ("On 12/31/2026.", "en", "On December thirty-first, twenty twenty-six."),
    ("On 04/05/2026.", "en", "On April fifth, twenty twenty-six."),
    ("On 31/12/2026.", "en", "On December thirty-first, twenty twenty-six."),
    ("On 04.05.2026.", "en", "On May fourth, twenty twenty-six."),
    ("04/05/2026 günü", "tr", "dört Mayıs iki bin yirmi altı günü"),
    ("In the 1990s.", "en", "In the nineteen nineties."), ("The 2010s", "en", "The twenty tens"),
    ("the '80s and late 70s", "en", "the eighties and late seventies"),
    ("It took 5 s.", "en", "It took five seconds."), ("A timeout of 30s.", "en", "A timeout of thirty seconds."),
])
def test_signs_dates_and_decades(written, language, said):
    assert spell_numbers(written, language) == said
