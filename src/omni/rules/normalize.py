"""Normalization for names, addresses, Arabic text, dates and currencies.

Normalization is a function, not a repair: it produces a key you can match on
and the display form it came from, and it refuses to invent a value. A date that
could be read two ways comes back as ambiguous with both readings, and a
currency conversion needs a rate that is inside the table's age limit.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from omni.core.exceptions import OmniError
from omni.rules.evaluator import FxTable

ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
#: Zero-width, direction and byte-order marks. U+061C ARABIC LETTER MARK belongs
#: with them: it is invisible, it carries no value, and leaving it in made a
#: written amount read as "not a number".
INVISIBLES = re.compile(r"[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
TATWEEL = "\u0640"
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"
DIGIT_TABLE = str.maketrans(ARABIC_INDIC + EXTENDED_ARABIC_INDIC, "0123456789" + "0123456789")
LETTER_TABLE = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ئ": "ي",
        "ؤ": "و",
        "ة": "ه",
        "ۀ": "ه",
        "ی": "ي",
        "ک": "ك",
        "ﻻ": "لا",
        "ﻷ": "لا",
        "ﻹ": "لا",
        "ﻵ": "لا",
    }
)
# The Arabic percent sign and the Arabic decimal and thousands separators are
# punctuation with a fixed Latin counterpart; leaving them in a matching key
# makes "١٢٪" and "12%" two different strings.
PUNCTUATION = str.maketrans({"ـ": "", "،": ",", "؛": ";", "؟": "?", "٪": "%", "٫": ".", "٬": ","})

HONORIFICS = (
    "السيد",
    "السيدة",
    "الاستاذ",
    "الأستاذ",
    "الاستاذة",
    "المهندس",
    "المهندسة",
    "الدكتور",
    "الدكتورة",
    "د",
    "م",
    "أ",
    "mr",
    "mrs",
    "ms",
    "dr",
    "eng",
)

ADDRESS_ABBREVIATIONS = {
    "ش.": "شارع",
    "ش": "شارع",
    "ميد": "ميدان",
    "م.": "ميدان",
    "ع.": "عمارة",
    "الط": "الطابق",
    "الدور": "الطابق",
}

CURRENCY_ALIASES = {
    "egp": "EGP",
    "ج.م": "EGP",
    "جم": "EGP",
    "جنيه": "EGP",
    "جنيهمصري": "EGP",
    "le": "EGP",
    "usd": "USD",
    "$": "USD",
    "dollar": "USD",
    "دولار": "USD",
    "eur": "EUR",
    "€": "EUR",
    "يورو": "EUR",
    "sar": "SAR",
    "ر.س": "SAR",
    "ريال": "SAR",
    "aed": "AED",
    "د.إ": "AED",
    "درهم": "AED",
    "gbp": "GBP",
    "£": "GBP",
    "د.ك": "KWD",
    "kd": "KWD",
    "kwd": "KWD",
    "ديناركويتي": "KWD",
    "د.ب": "BHD",
    "bhd": "BHD",
    "ديناربحريني": "BHD",
    "د.أ": "JOD",
    "jod": "JOD",
    "ديناراردني": "JOD",
    "د.ت": "TND",
    "tnd": "TND",
    "دينارتونسي": "TND",
    "د.ج": "DZD",
    "dzd": "DZD",
    "دينارجزائري": "DZD",
    "د.م": "MAD",
    "mad": "MAD",
    "درهممغربي": "MAD",
    "د.ل": "LYD",
    "lyd": "LYD",
    "دينارليبي": "LYD",
    "د.ا": "IQD",
    "iqd": "IQD",
    "دينارعراقي": "IQD",
    "ر.ق": "QAR",
    "qar": "QAR",
    "ريالقطري": "QAR",
    "ر.ع": "OMR",
    "omr": "OMR",
    "ريالعماني": "OMR",
    "ر.ي": "YER",
    "yer": "YER",
    "رياليمني": "YER",
    "ل.س": "SYP",
    "syp": "SYP",
    "ليرةسورية": "SYP",
    "lbp": "LBP",
    "ليرةلبنانية": "LBP",
    "sdg": "SDG",
    "جنيهسوداني": "SDG",
    "درهماماراتي": "AED",
    "ريالقطري ": "QAR",
}

ARABIC_MONTHS = {
    "يناير": 1,
    "فبراير": 2,
    "مارس": 3,
    "ابريل": 4,
    "أبريل": 4,
    "مايو": 5,
    "يونيو": 6,
    "يونيه": 6,
    "يوليو": 7,
    "يوليه": 7,
    "اغسطس": 8,
    "أغسطس": 8,
    "سبتمبر": 9,
    "اكتوبر": 10,
    "أكتوبر": 10,
    "نوفمبر": 11,
    "ديسمبر": 12,
}

ENGLISH_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


class NormalizationError(OmniError):
    """Raised when a value cannot be normalized without inventing data."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RULES-020", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a code from the rules range."""
        super().__init__(message, code=code, context=context or {})


# ------------------------------------------------------------------ Arabic text


def strip_diacritics(text: str) -> str:
    """Remove Arabic diacritics and the superscript alef."""
    return ARABIC_DIACRITICS.sub("", text)


def normalize_digits(text: str) -> str:
    """Map Arabic-Indic and extended Arabic-Indic digits to ASCII digits."""
    return text.translate(DIGIT_TABLE)


def has_arabic_indic_digits(text: str) -> bool:
    """True when the text contains an Arabic-Indic digit."""
    return any(char in ARABIC_INDIC or char in EXTENDED_ARABIC_INDIC for char in text)


def fold_letters(text: str) -> str:
    """Unify the letter variants that Arabic writers use interchangeably."""
    return text.translate(LETTER_TABLE)


def fold(text: str) -> str:
    """The matching key for Arabic text: no diacritics, no letter variants, ASCII digits."""
    cleaned = unicodedata.normalize("NFKC", text)
    cleaned = INVISIBLES.sub("", cleaned)
    cleaned = cleaned.replace(TATWEEL, "")
    cleaned = strip_diacritics(cleaned)
    cleaned = normalize_digits(cleaned)
    cleaned = fold_letters(cleaned)
    cleaned = cleaned.translate(PUNCTUATION)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def digit_readings(text: str) -> tuple[Decimal | None, Decimal | None]:
    """Return the direct and the reversed reading of the number in ``text``.

    An Arabic document generator can emit a number with its digits in visual
    order, so the caller gets both readings and must prove which one closes its
    arithmetic instead of trusting the written order.
    """
    readings: list[Decimal | None] = []
    for candidate in (
        normalize_digits(text).replace(",", "").strip(),
        normalize_digits(text[::-1]).replace(",", "").strip(),
    ):
        try:
            readings.append(Decimal(candidate))
        except Exception:  # a non-numeric run has no reading
            readings.append(None)
    return readings[0], readings[1]


@dataclass(frozen=True, slots=True)
class NormalizedName:
    """A name as written, and the key it matches on."""

    display: str
    key: str
    honorific: str = ""

    def to_dict(self) -> dict[str, str]:
        """Serialise for the report."""
        return {"display": self.display, "key": self.key, "honorific": self.honorific}


def normalize_name(value: str) -> NormalizedName:
    """Normalize a person or company name and strip a leading honorific."""
    display = re.sub(r"\s+", " ", value).strip()
    honorific = ""
    parts = display.split(" ")
    if parts:
        first = parts[0].strip(".").lower()
        if first in HONORIFICS or parts[0] in HONORIFICS:
            honorific = parts[0]
            display = " ".join(parts[1:]).strip()
    return NormalizedName(display=display, key=fold(display), honorific=honorific)


@dataclass(frozen=True, slots=True)
class NormalizedAddress:
    """An address as written, its key, and the building number when one is present."""

    display: str
    key: str
    building_number: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "display": self.display,
            "key": self.key,
            "building_number": self.building_number,
        }


def normalize_address(value: str) -> NormalizedAddress:
    """Normalize an address: digits, abbreviations, punctuation and spacing."""
    text = normalize_digits(fold(re.sub(r"\s+", " ", value).strip()))
    for abbreviation, expansion in sorted(
        ADDRESS_ABBREVIATIONS.items(), key=lambda item: -len(item[0])
    ):
        if text.startswith(abbreviation):
            text = expansion + text[len(abbreviation) :]
            break
    text = re.sub(r"[^\w\s\-/]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    match = re.search(r"(?:رقم|no\.?|#)\s*(\d+)", text)
    building = match.group(1) if match else None
    return NormalizedAddress(display=value.strip(), key=text, building_number=building)


# ---------------------------------------------------------------------- dates


@dataclass(frozen=True, slots=True)
class DateReading:
    """A parsed date, or the two readings when the text is ambiguous."""

    value: date | None
    candidates: tuple[date, ...] = ()
    ambiguous: bool = False
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "value": self.value.isoformat() if self.value else None,
            "candidates": [candidate.isoformat() for candidate in self.candidates],
            "ambiguous": self.ambiguous,
            "reason": self.reason,
        }


def _build(year: int, month: int, day: int) -> date | None:
    if 0 <= year < 100:
        # A two-digit year in a client export means 2026, never the year 26. Read
        # literally, "3/12/26" came back as 0026-12-03: a value, a clean trace, and
        # a date no business file means. The window is the POSIX one: 00-68 is
        # 2000-2068 and 69-99 is 1969-1999, so the reading is predictable and the
        # same in every tool that reads the same file.
        year += 2000 if year <= 68 else 1900
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date_text(text: str, *, day_first: bool | None = None) -> DateReading:
    """Read a date from text, without guessing when the text allows two readings."""
    raw = normalize_digits(strip_diacritics(text)).strip()
    if not raw:
        return DateReading(None, reason="empty")
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if iso:
        value = _build(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        return DateReading(value, reason="" if value else "not a calendar date")
    named = re.fullmatch(r"(\d{1,2})\s+([^\d\s]+)\s+(\d{4})", raw)
    if named:
        month = ARABIC_MONTHS.get(named.group(2)) or ENGLISH_MONTHS.get(named.group(2).lower()[:3])
        if month:
            value = _build(int(named.group(3)), month, int(named.group(1)))
            return DateReading(value, reason="" if value else "not a calendar date")
    english = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", raw)
    if english:
        month = ENGLISH_MONTHS.get(english.group(1).lower()[:3])
        if month:
            value = _build(int(english.group(3)), month, int(english.group(2)))
            return DateReading(value, reason="" if value else "not a calendar date")
    numeric = re.fullmatch(r"(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})", raw)
    if numeric:
        first, second, third = (int(part) for part in numeric.groups())
        if len(numeric.group(1)) == 4:
            value = _build(first, second, third)
            return DateReading(value, reason="" if value else "not a calendar date")
        day_first_reading = _build(third, second, first)
        month_first_reading = _build(third, first, second)
        if first > 12 >= second:
            return DateReading(
                day_first_reading, reason="" if day_first_reading else "not a calendar date"
            )
        if second > 12 >= first:
            return DateReading(
                month_first_reading, reason="" if month_first_reading else "not a calendar date"
            )
        if day_first is True:
            return DateReading(day_first_reading)
        if day_first is False:
            return DateReading(month_first_reading)
        candidates = tuple(
            candidate
            for candidate in (day_first_reading, month_first_reading)
            if candidate is not None
        )
        if len(candidates) == 2:
            return DateReading(
                None,
                candidates=candidates,
                ambiguous=True,
                reason="the text reads as two different dates",
            )
        if candidates:
            return DateReading(candidates[0])
    return DateReading(None, reason="no date pattern matched")


# ------------------------------------------------------------------ currencies


def normalize_currency(value: str) -> str:
    """Map a currency symbol or name to its ISO 4217 code.

    The written form is looked up before the folded one, because folding erases a
    distinction money depends on: ``د.إ`` (dirham) and ``د.أ`` (dinar) both fold to
    ``د.ا``, so a folded-only lookup lost the dirham altogether and could not tell
    the two apart.
    """
    raw = value.strip().lower().replace(" ", "")
    key = fold(value).strip().lower().replace(" ", "")
    for candidate in (raw, key):
        if candidate in CURRENCY_ALIASES:
            return CURRENCY_ALIASES[candidate]
    upper = key.upper()
    if len(upper) == 3 and upper.isalpha():
        return upper
    raise NormalizationError(
        "the currency is not recognised", code="OMNI-RULES-021", context={"value": value[:40]}
    )


def convert_currency(
    amount: Decimal, base: str, quote: str, table: FxTable, on_date: date
) -> Decimal:
    """Convert an amount with a dated rate table, rounded to two places."""
    rate = table.rate(base.upper(), quote.upper(), on_date)
    return (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
