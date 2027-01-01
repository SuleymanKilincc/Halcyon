"""
Numbers, times, prices and units as words, for a voice that reads letters.

Piper hands its text to espeak, which knows how "%180" is said. Supertonic reads the characters
themselves, and Whisper heard "nemi %180" back as "nemi 1780", and "1.250,50 TL" and "-40 °C" as
nonsense (31 December 2026, voices M1 and F2). So everything with a digit is written out here first.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_TR_ONES = ("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_TR_TENS = ("", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_TR_BIG = ("", "bin", "milyon", "milyar", "trilyon")
_TR_ORDINAL = {"sıfır": "sıfırıncı", "bir": "birinci", "iki": "ikinci", "üç": "üçüncü", "dört": "dördüncü", "beş": "beşinci",
               "altı": "altıncı", "yedi": "yedinci", "sekiz": "sekizinci", "dokuz": "dokuzuncu", "on": "onuncu",
               "yirmi": "yirminci", "otuz": "otuzuncu", "kırk": "kırkıncı", "elli": "ellinci", "altmış": "altmışıncı",
               "yetmiş": "yetmişinci", "seksen": "sekseninci", "doksan": "doksanıncı", "yüz": "yüzüncü", "bin": "bininci",
               "milyon": "milyonuncu", "milyar": "milyarıncı", "trilyon": "trilyonuncu"}
_EN_ONES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
            "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
_EN_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_EN_BIG = ("", "thousand", "million", "billion", "trillion")
_EN_ORDINAL = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
               "twelve": "twelfth"}
_LARGEST = 10 ** 15

_MONTHS = {
    "tr": ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December"),
}
# Written after a number. The longer ones come first in the pattern, so "km/h" is not read as "km".
_UNITS = {
    "tr": {"°C": "derece", "°F": "fahrenhayt derece", "°": "derece", "km/sa": "kilometre bölü saat", "km/h": "kilometre bölü saat",
           "m/s": "metre bölü saniye", "kg": "kilogram", "mg": "miligram", "g": "gram", "km": "kilometre", "cm": "santimetre",
           "mm": "milimetre", "m": "metre", "ml": "mililitre", "L": "litre", "TB": "terabayt", "GiB": "gigabayt",
           "GB": "gigabayt", "MB": "megabayt", "KB": "kilobayt", "ms": "milisaniye", "sn": "saniye", "dk": "dakika",
           "GHz": "gigahertz", "MHz": "megahertz", "kHz": "kilohertz", "Hz": "hertz", "kWh": "kilovat saat", "kW": "kilovat",
           "W": "vat", "V": "volt", "mAh": "miliamper saat", "TL": "lira", "₺": "lira", "$": "dolar", "€": "avro"},
    "en": {"°C": "degrees Celsius", "°F": "degrees Fahrenheit", "°": "degrees", "km/h": "kilometers per hour",
           "m/s": "meters per second", "kg": "kilograms", "mg": "milligrams", "g": "grams", "km": "kilometers",
           "cm": "centimeters", "mm": "millimeters", "m": "meters", "ml": "milliliters", "L": "liters", "TB": "terabytes",
           "GiB": "gigabytes", "GB": "gigabytes", "MB": "megabytes", "KB": "kilobytes", "ms": "milliseconds",
           "s": "seconds", "min": "minutes", "GHz": "gigahertz", "MHz": "megahertz", "kHz": "kilohertz", "Hz": "hertz",
           "kWh": "kilowatt hours", "kW": "kilowatts", "W": "watts", "V": "volts", "mAh": "milliamp hours", "TL": "lira",
           "₺": "lira", "$": "dollars", "€": "euros", "%": "percent"},
}
_CENTS = {"tr": {"TL": "kuruş", "₺": "kuruş", "$": "sent", "€": "sent"},
          "en": {"TL": "kuruş", "₺": "kuruş", "$": "cents", "€": "cents"}}
_POINT = {"tr": "nokta", "en": "point"}
_MINUS = {"tr": "eksi", "en": "minus"}
_TO = {"tr": "ila", "en": "to"}


def cardinal(number: int, language: str) -> str:
    """1250 -> "bin iki yüz elli" / "one thousand two hundred fifty"."""
    if number < 0:
        return f"{_MINUS[language]} {cardinal(-number, language)}"
    if number >= _LARGEST:
        return digits(str(number), language)
    if number == 0:
        return (_TR_ONES if language == "tr" else _EN_ONES)[0]
    groups, words = [], []
    while number:
        groups.append(number % 1000)
        number //= 1000
    for power in range(len(groups) - 1, -1, -1):
        group = groups[power]
        if not group:
            continue
        if language == "tr":
            if not (power == 1 and group == 1):        # "bin", not "bir bin"
                words.append(_below_thousand_tr(group))
            words.append(_TR_BIG[power])
        else:
            words += [_below_thousand_en(group), _EN_BIG[power]]
    return " ".join(word for word in words if word)


def _below_thousand_tr(number: int) -> str:
    hundreds, tens, ones = number // 100, number // 10 % 10, number % 10
    words = [_TR_ONES[hundreds] if hundreds > 1 else "", "yüz" if hundreds else "", _TR_TENS[tens], _TR_ONES[ones] if ones else ""]
    return " ".join(word for word in words if word)


def _below_thousand_en(number: int) -> str:
    words = [_EN_ONES[number // 100], "hundred"] if number >= 100 else []
    rest = number % 100
    if rest >= 20:
        words.append(_EN_TENS[rest // 10] + ("-" + _EN_ONES[rest % 10] if rest % 10 else ""))
    elif rest:
        words.append(_EN_ONES[rest])
    return " ".join(words)


def digits(text: str, language: str) -> str:
    """One by one: "0532" -> "sıfır beş üç iki"."""
    ones = _TR_ONES if language == "tr" else _EN_ONES
    return " ".join(ones[int(digit)] for digit in text)


def ordinal(number: int, language: str) -> str:
    words = cardinal(number, language)
    if language == "tr":
        head, _, last = words.rpartition(" ")
        return f"{head} {_TR_ORDINAL[last]}".strip()
    cut = max(words.rfind(" "), words.rfind("-")) + 1
    last = words[cut:]
    return words[:cut] + _EN_ORDINAL.get(last, last[:-1] + "ieth" if last.endswith("y") else last + "th")


def _whole(text: str, language: str) -> str:
    """A run of digits: a code or a phone number when it starts with 0, a number otherwise."""
    return digits(text, language) if len(text) > 1 and text[0] == "0" else cardinal(int(text), language)


def _number(text: str, language: str) -> str:
    """"1.250,50", "1,250.50", "3.5", "0.4.1" or "42", each in its own language's way of writing it."""
    thousands, decimal = (".", ",") if language == "tr" else (",", ".")
    if re.fullmatch(rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+(?:{re.escape(decimal)}\d+)?", text):
        text = text.replace(thousands, "")
    if text.count(",") > 1 or ("," in text and language == "en"):      # not how this language writes one: say the runs
        return " ".join(_whole(part, language) for part in re.split("[.,]", text))
    if "," in text:
        whole, _, rest = text.partition(",")
        return f"{_number(whole, language)} virgül {_number(rest, language)}"
    if "." in text:
        parts = text.split(".")
        if language == "en" and len(parts) == 2:       # 3.15 GB: "three point one five"
            return f"{_whole(parts[0], language)} point {digits(parts[1], language)}"
        return f" {_POINT[language]} ".join(_whole(part, language) for part in parts)
    return _whole(text, language)


def _amount(text: str, unit: str, language: str) -> str:
    """A number and its unit; money with two decimals is said as two sums."""
    decimal = "," if language == "tr" else "."
    whole, _, rest = text.rpartition(decimal)
    if unit in _CENTS[language] and whole and len(rest) == 2:
        cents = f" {cardinal(int(rest), language)} {_CENTS[language][unit]}" if int(rest) else ""
        return f"{_number(whole, language)} {_UNITS[language][unit]}{cents}"
    return f"{_number(text, language)} {_UNITS[language][unit]}"


def _clock(hour: str, minute: str, suffix: str, language: str) -> str:
    h, m = int(hour), int(minute)
    if language == "tr":
        if m == 30 and suffix[:1] == "t":              # "07:30'ta": the writer said "yedi buçukta"
            return f"{cardinal(h, 'tr')} buçuk{suffix}"
        rest = "" if not m else f" sıfır {cardinal(m, 'tr')}" if m < 10 else f" {cardinal(m, 'tr')}"
        return cardinal(h, "tr") + rest + suffix
    if not m:
        return f"{cardinal(h, 'en')} o'clock" if 0 < h <= 12 else f"{cardinal(h, 'en')} hundred"
    return f"{cardinal(h, 'en')} {'oh ' if m < 10 else ''}{cardinal(m, 'en')}"


def _year(number: int, language: str) -> str:
    """English says a year in two halves: "twenty twenty-six"."""
    if language == "tr" or not 1100 <= number <= 2099 or 2000 <= number <= 2009:
        return cardinal(number, language)
    high, low = divmod(number, 100)
    return f"{cardinal(high, 'en')} {'hundred' if not low else ('oh ' if low < 10 else '') + cardinal(low, 'en')}"


_NUMBER = r"\d+(?:[.,]\d+)*"
_SUFFIX = r"(?:['’]([a-zçğıöşü]+))?"
_SIGN = r"(?<![\w.,)-])[-−–](?=\d)"
_MONEY = "[₺$€]"


def _units_pattern(language: str) -> str:
    return "|".join(re.escape(unit) for unit in sorted(_UNITS[language], key=len, reverse=True))


def _decade(number: int) -> str:
    """"the 1990s" -> "nineteen nineties", "the 80s" -> "eighties"."""
    said = _year(number, "en") if number > 99 else cardinal(number, "en")
    return said[:-1] + "ies" if said.endswith("y") else said + "s"


def spell_numbers(text: str, language: str) -> str:
    """Everything written with digits, as it is said in `language` ("tr" or "en")."""
    language = language if language in _UNITS else "en"
    if not any(character.isdigit() for character in text):
        return text
    months = _MONTHS[language]

    def date(day: str, month: str, year: str) -> str | None:
        if not (1 <= int(day) <= 31 and 1 <= int(month) <= 12):
            return None
        said = cardinal(int(day), "tr") if language == "tr" else ordinal(int(day), "en")
        name = months[int(month) - 1]
        return f"{said} {name} {_year(int(year), language)}" if language == "tr" else f"{name} {said}, {_year(int(year), language)}"

    def swap(pattern: str, said: Callable[[re.Match[str]], str | None], flags: int = 0) -> None:
        nonlocal text
        text = re.sub(pattern, lambda m: m.group(0) if (new := said(m)) is None else new, text, flags=flags)

    swap(r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: date(m[3], m[2], m[1]))
    if language == "en":
        # With slashes, English text is read the American way: 04/05/2026 is April fifth. 31/12/2026 can
        # only be the other order, and is left to the line below. With dots the day always comes first.
        swap(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", lambda m: date(m[2], m[1], m[3]))
        # A bare "80s" may be eighty seconds ("a timeout of 80s"), so it needs a word that says otherwise.
        swap(r"\b(1[1-9]\d0|20\d0)['’]?s\b", lambda m: _decade(int(m[1])))
        swap(r"\b(the|early|late|mid)([ -])['’]?([1-9]0)['’]?s\b", lambda m: f"{m[1]}{m[2]}{_decade(int(m[3]))}", re.IGNORECASE)
    swap(rf"\b(\d{{1,2}})[./](\d{{1,2}})[./](\d{{4}})\b{_SUFFIX}", lambda m: (said := date(m[1], m[2], m[3])) and said + (m[4] or ""))
    swap(rf"\b([01]?\d|2[0-4]):([0-5]\d)(?::\d\d)?\b{_SUFFIX}", lambda m: _clock(m[1], m[2], m[3] or "", language))
    # A price below zero, with its sign on either side of the symbol; in "5$-10$" the line is a range.
    for below in (rf"(?<![\w.,)-])[-−–]\s?({_MONEY})\s?({_NUMBER}){_SUFFIX}", rf"(?<!\d)(?<!\d\s)({_MONEY})\s?[-−–]({_NUMBER}){_SUFFIX}"):
        swap(below, lambda m: f"{_MINUS[language]} {_amount(m[2], m[1], language)}{m[3] or ''}")
    swap(_SIGN, lambda m: f"{_MINUS[language]} ")
    swap(rf"(?<=\d)\s?[-–]\s?(?={_MONEY}?\d)", lambda m: f" {_TO[language]} ")
    if language == "tr":
        swap(rf"%\s?({_NUMBER}){_SUFFIX}", lambda m: f"yüzde {_number(m[1], 'tr')}{m[2] or ''}")
    swap(rf"({_MONEY})\s?({_NUMBER}){_SUFFIX}", lambda m: _amount(m[2], m[1], language) + (m[3] or ""))
    swap(rf"({_NUMBER})\s?({_units_pattern(language)})(?![\w/]){_SUFFIX}", lambda m: _amount(m[1], m[2], language) + (m[3] or ""))
    if language == "en":
        swap(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: ordinal(int(m[1]), "en"))
        swap(rf"\b((?:{'|'.join(months)})(?: \d{{1,2}},?)?|in|since|by|of|until) (\d{{4}})\b", lambda m: f"{m[1]} {_year(int(m[2]), 'en')}")
    else:
        swap(r"\b(\d{1,4})\.(?=\s[a-zçğıöşü])", lambda m: ordinal(int(m[1]), "tr"))
    text = re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", text)      # RTX4060: "RTX four thousand sixty"
    swap(rf"({_NUMBER}){_SUFFIX}", lambda m: _number(m[1], language) + (m[2] or ""))
    return re.sub(r"\s{2,}", " ", text)
