"""Turning what a document shows into numbers a ledger can trust.

Arabic documents mix three digit sets, two decimal separators and a minus sign
that is sometimes a hyphen and sometimes U+2212. Everything here is about not
guessing: a value that cannot be read returns ``None`` rather than a plausible
number, and a value that is read keeps the shape it was written in.
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Final

ARABIC_INDIC: Final[str] = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_ARABIC_INDIC: Final[str] = "۰۱۲۳۴۵۶۷۸۹"
ASCII_DIGITS: Final[str] = "0123456789"

_DIGIT_MAP: Final[dict[str, str]] = {
    **{char: ASCII_DIGITS[index] for index, char in enumerate(ARABIC_INDIC)},
    **{char: ASCII_DIGITS[index] for index, char in enumerate(EXTENDED_ARABIC_INDIC)},
}

# U+066B ARABIC DECIMAL SEPARATOR, U+066C ARABIC THOUSANDS SEPARATOR, U+060C
# ARABIC COMMA, plus the Western forms and the thin space used in some invoices.
DECIMAL_SEPARATORS: Final[tuple[str, ...]] = ("٫", ".")
GROUP_SEPARATORS: Final[tuple[str, ...]] = ("٬", ",", "\u00a0", "\u202f", " ", "'")
MINUS_SIGNS: Final[tuple[str, ...]] = ("-", "\u2212", "−", "−", "﴿")

TASHKEEL: Final[str] = "\u064b-\u0652\u0670\u0640"
_ARABIC_DIACRITICS = re.compile(f"[{TASHKEEL}]")
#: Invisible direction marks: ALM, LRM, RLM, the embedding/override pair and the
#: isolates. A PDF generator and an Arabic OCR pass both leave them around a
#: number, and none of them is a character a reader can see or a number may keep.
BIDI_MARKS: Final[str] = "\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069"
_BIDI = re.compile(f"[{BIDI_MARKS}]")
_SPACES = re.compile(r"\s+")
_NUMBERISH = re.compile(r"^[0-9.,٫٬\s'+-]+$")
#: A thousands group holds exactly three digits; any other tail is a decimal.
GROUP_TAIL_DIGITS: Final[int] = 3
#: Three places or more cannot be an amount, which is what makes a mirror possible.
IMPOSSIBLE_MONEY_PLACES: Final[int] = 3

CURRENCY_TOKENS: Final[tuple[str, ...]] = (
    "جنيه",
    "ج.م",
    "جم",
    "EGP",
    "ريال",
    "SAR",
    "درهم",
    "AED",
    "دينار",
    "KWD",
    "دولار",
    "USD",
    "$",
    "€",
    "EUR",
    "£",
    "GBP",
)


def fold_digits(text: str) -> str:
    """Map Arabic-Indic and Persian digits to ASCII, leaving everything else."""
    return "".join(_DIGIT_MAP.get(char, char) for char in text)


def strip_tashkeel(text: str) -> str:
    """Remove Arabic diacritics and the tatweel, which OCR and PDFs sprinkle in."""
    return _ARABIC_DIACRITICS.sub("", text)


def unify_arabic(text: str) -> str:
    """Normalise alef/ya/ta-marbuta variants so labels match however they were typed."""
    folded = _BIDI.sub("", strip_tashkeel(unicodedata.normalize("NFKC", text)))
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        folded = folded.replace(source, target)
    return _SPACES.sub(" ", folded).strip()


def normalize_text(text: str) -> str:
    """Fold digits, unify Arabic letters, casefold Latin and collapse whitespace."""
    return unify_arabic(fold_digits(text)).casefold()


def _strip_currency(text: str) -> str:
    cleaned = text
    for token in CURRENCY_TOKENS:
        cleaned = cleaned.replace(token, " ")
    return cleaned


def _mark_is_decimal(digits_after: int) -> bool:
    """Whether a lone mark with ``digits_after`` digits after it is a decimal mark.

    A thousands group holds exactly three digits, so three digits is the
    ambiguous grouping case and everything except three (and a bare ``12.``) is a
    decimal.
    """
    if digits_after == 0:
        return False
    return digits_after != GROUP_TAIL_DIGITS


def parse_amount(text: str | None, *, decimal_hint: str | None = None) -> Decimal | None:
    """Read one amount as a ``Decimal``, or ``None`` when the text is not one.

    ``decimal_hint`` is ``","`` for documents that write ``1.234,56``; without a
    hint the separator that appears last wins, which is the only rule that reads
    both European and English invoices correctly.

    One mark, and the digits after it, settle the rest:

    * three digits after a lone mark is a thousands group, so ``1.234`` is 1234.
      That shape is genuinely ambiguous (it also reads as 1.234), and this reader
      chooses thousands because the documents it reads are invoices and
      statements where the dot and the comma group thousands far more often than
      they carry three decimals; ``omni.normalization.numbers.read_number``
      reads the same value and reports the other reading as an alternative, so
      the doubt reaches the screen instead of dying here;
    * any other tail (one, two, or four and more digits) cannot be a thousands
      group, because a group holds exactly three digits, so it is a decimal:
      ``1.2345`` is 1.2345, never 12345;
    * a trailing sign is a negative, the way accounting exports write it.

    These are the same rules ``omni.normalization.numbers`` applies; the two
    readers are held against each other in
    ``tests/test_extract_and_normalization_agree.py``.
    """
    if text is None:
        return None
    raw = normalize_text(_strip_currency(str(text))).strip()
    if not raw:
        return None
    negative = False
    # `--5` و`-(1,234.56)` فيهم أكتر من إشارة: مش رقم واحد، والقراءة القديمة كانت
    # بتشيل كل الإشارات وتقراه 5 و-1234.56. الرقم اللي مش متأكدين من إشارته
    # مايتحسبش.
    if sum(raw.count(mark) for mark in "-−(") > 1:
        return None
    if raw[0] in "-−(" or raw[-1] == ")" or raw[-1] in "-−":
        negative = raw[0] in "-−(" or raw[-1] == ")" or raw[-1] in "-−"
        raw = raw.strip("-−()").strip()
    raw = raw.replace("٫", ".").replace("٬", ",")
    if not raw or not _NUMBERISH.match(raw):
        return None
    dots = raw.count(".")
    commas = raw.count(",")
    # العلامة اللي بتتكرر لازم تجمّع تلات خانات في كل مرة. `1.2.3` مش رقم واحد،
    # والقراءة القديمة كانت بتشيل النقط وتقراه 123 — رقم غلط من غير أي شكوى.
    # (بنفحص العلامة اللي لوحدها بس: `1.234,56` فيها العلامتين وده شكل سليم.)
    if dots > 1 and not commas and any(len(group) != 3 for group in raw.split(".")[1:]):
        return None
    if commas > 1 and not dots and any(len(group) != 3 for group in raw.split(",")[1:]):
        return None
    decimal_separator: str | None = None
    if decimal_hint is not None:
        decimal_separator = decimal_hint
    elif dots and commas:
        decimal_separator = "," if raw.rfind(",") > raw.rfind(".") else "."
    elif commas and dots == 0:
        digits_after = len(raw) - raw.rfind(",") - 1
        decimal_separator = "," if commas == 1 and _mark_is_decimal(digits_after) else None
    elif dots:
        digits_after = len(raw) - raw.rfind(".") - 1
        decimal_separator = "." if dots == 1 and _mark_is_decimal(digits_after) else None
    integer_part = raw
    fraction = ""
    if decimal_separator is not None and decimal_separator in raw:
        cut = raw.rfind(decimal_separator)
        integer_part, fraction = raw[:cut], raw[cut + 1 :]
    for separator in GROUP_SEPARATORS:
        integer_part = integer_part.replace(separator, "")
    integer_part = integer_part.replace(".", "").replace(",", "")
    if not integer_part and not fraction:
        return None
    if not (integer_part.isdigit() or integer_part == "") or not (
        fraction.isdigit() or fraction == ""
    ):
        return None
    candidate = f"{integer_part or '0'}.{fraction}" if fraction else (integer_part or "0")
    try:
        value = Decimal(candidate)
    except InvalidOperation:
        return None
    return -value if negative else value


def format_amount(value: Decimal, *, places: int = 2) -> str:
    """Render an amount with a fixed number of places, half-up."""
    quantised = value.quantize(Decimal(1).scaleb(-places))
    return f"{quantised:.{places}f}"


#: A year outside this range cannot date a document. It is the signature of
#: digits laid out in visual order, where 2026 arrives from the file as 6202.
PLAUSIBLE_YEARS: Final[tuple[int, int]] = (1900, 2100)

_DATE_PATTERNS: Final[tuple[tuple[str, str], ...]] = (
    ("%Y-%m-%d", r"(\d{4})-(\d{1,2})-(\d{1,2})"),
    ("%Y/%m/%d", r"(\d{4})/(\d{1,2})/(\d{1,2})"),
    ("%d/%m/%Y", r"(\d{1,2})/(\d{1,2})/(\d{4})"),
    ("%d-%m-%Y", r"(\d{1,2})-(\d{1,2})-(\d{4})"),
    ("%d.%m.%Y", r"(\d{1,2})\.(\d{1,2})\.(\d{4})"),
)


def parse_date_iso(text: str | None, *, allow_reversal: bool = True) -> str | None:
    """Read a date and return ``YYYY-MM-DD``, or ``None``.

    Day-first is assumed for the ambiguous ``03/04/2026`` shape because the
    documents this runs on are Egyptian; a year-first date is never ambiguous.

    A year outside ``PLAUSIBLE_YEARS`` is not a date a document can carry: it is
    what a visual-order file looks like, where 2026 arrives as 6202. The mirror
    is read and returned only when it is plausible; when neither reading gives a
    year a document could have, the answer is ``None``, never a date in 6202.
    """
    if text is None:
        return None
    raw = normalize_text(str(text)).strip()
    # Some extractors put spaces around the separators ("2026 / 01 / 02").
    raw = re.sub(r"\s*([-/.])\s*", r"\1", raw)
    written = _read_date_token(raw)
    if written is None:
        return None
    if _plausible_year(written):
        return written
    if not allow_reversal:
        return None
    # A year no document can carry is evidence about the order of its digits, and
    # nothing else: the mirror of 6202 is 2026, while the day and the month were
    # written the right way round and stay where they are. Only the year moves.
    mirrored = _read_date_token(_mirror_the_year(raw))
    if mirrored is None or not _plausible_year(mirrored):
        return None
    return mirrored


def _mirror_the_year(raw: str) -> str:
    """``raw`` with the four-digit year's digits reversed, and nothing else."""
    return re.sub(r"\d{4}", lambda match: match.group(0)[::-1], raw)


def parse_date_as_written(text: str | None) -> str | None:
    """The date exactly as the file writes it, even when its year is impossible.

    ``parse_date_iso`` decides an order; this one reports the reading that order
    was chosen against, so a reviewer can see ``6202-10-13`` beside the
    ``2026-10-13`` that was used.
    """
    if text is None:
        return None
    raw = normalize_text(str(text)).strip()
    raw = re.sub(r"\s*([-/.])\s*", r"\1", raw)
    return _read_date_token(raw)


def _read_date_token(raw: str) -> str | None:
    """The date ``raw`` writes as ``YYYY-MM-DD``, with no opinion about the year."""
    match = re.search(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", raw)
    if match is None:
        return None
    token = re.sub(r"[-/.]", "-", match.group(0))
    for fmt, pattern in _DATE_PATTERNS:
        found = re.fullmatch(pattern, token)
        if found is None:
            continue
        parts = [int(group) for group in found.groups()]
        if fmt.startswith("%Y"):
            year, month, day = parts
        else:
            day, month, year = parts
        # 31/02 و29/02/2025 مكتوبين كأنهم تواريخ، ومفيش يوم بالاسم ده في التقويم.
        # القراءة القديمة كانت بترجّع «2026-02-31» — تاريخ مش موجود بيتحفظ كأنه
        # سليم، وده رقم غلط بصمت في عمود تاريخ.
        try:
            datetime.date(year, month, day)
        except ValueError:
            return None
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _plausible_year(iso: str) -> bool:
    """Whether ``iso`` carries a year a document can actually be dated."""
    return PLAUSIBLE_YEARS[0] <= int(iso[:4]) <= PLAUSIBLE_YEARS[1]


def reversed_arabic_amount(text: str | None) -> Decimal | None:
    """Read an Arabic-Indic amount that a shaping engine emitted reversed.

    Some generators (and some PDF exporters) lay Arabic-Indic digits out in
    visual order, so ``٤١٠.٤٠`` comes out of the file as ``٠٤.٠١٤``.

    This function computes the mirror and nothing else: whether the mirror is the
    number is the caller's decision, because the evidence differs by document. In
    a real Arabic invoice the whole line is read backwards and the mirror is the
    amount; in a document whose digits were extracted in logical order the mirror
    is 4014 for a correct 410.40. ``omni.normalization.reversal.read_reversed_arabic``
    states the rule this repository would apply (mirror only when the written
    reading cannot be money) and reports it in Arabic.
    """
    raw = "" if text is None else str(text).strip()
    if not any(char in ARABIC_INDIC or char in EXTENDED_ARABIC_INDIC for char in raw):
        return None
    folded = fold_digits(raw)
    return parse_amount(folded[::-1])


def digits_in(text: str) -> str:
    """Every digit in ``text``, folded to ASCII. Used for reference numbers."""
    return "".join(char for char in fold_digits(text) if char.isdigit())


def looks_like_amount(text: str) -> bool:
    """Cheap test used to decide whether a cell or word can be an amount."""
    return parse_amount(text) is not None


def similarity(left: str, right: str) -> float:
    """Character-level similarity of two normalised labels, in ``[0, 1]``.

    A small, dependency-free ratio is enough for label matching: the labels are
    short and come from a fixed vocabulary.
    """
    first = normalize_text(left)
    second = normalize_text(right)
    if not first or not second:
        return 0.0
    if first == second:
        return 1.0
    if first in second or second in first:
        return 0.9
    common = sum(1 for char in set(first) if char in second)
    return common / max(len(set(first)), len(set(second)))
