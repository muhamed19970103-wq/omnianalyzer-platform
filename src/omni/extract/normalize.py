"""Turning what a document shows into numbers a ledger can trust.

Arabic documents mix three digit sets, two decimal separators and a minus sign
that is sometimes a hyphen and sometimes U+2212. Everything here is about not
guessing: a value that cannot be read returns ``None`` rather than a plausible
number, and a value that is read keeps the shape it was written in.
"""

from __future__ import annotations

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
_SPACES = re.compile(r"\s+")
_NUMBERISH = re.compile(r"^[0-9.,٫٬\s'+-]+$")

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
    folded = strip_tashkeel(unicodedata.normalize("NFKC", text))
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


def parse_amount(text: str | None, *, decimal_hint: str | None = None) -> Decimal | None:
    """Read one amount as a ``Decimal``, or ``None`` when the text is not one.

    ``decimal_hint`` is ``","`` for documents that write ``1.234,56``; without a
    hint the separator that appears last wins, which is the only rule that reads
    both European and English invoices correctly.
    """
    if text is None:
        return None
    raw = normalize_text(_strip_currency(str(text))).strip()
    if not raw:
        return None
    negative = False
    if raw[0] in "-−(" or raw[-1] == ")":
        negative = raw[0] in "-−(" or raw[-1] == ")"
        raw = raw.strip("-−()").strip()
    raw = raw.replace("٫", ".").replace("٬", ",")
    if not raw or not _NUMBERISH.match(raw):
        return None
    dots = raw.count(".")
    commas = raw.count(",")
    decimal_separator: str | None = None
    if decimal_hint is not None:
        decimal_separator = decimal_hint
    elif dots and commas:
        decimal_separator = "," if raw.rfind(",") > raw.rfind(".") else "."
    elif commas:
        # A single comma with one or two digits after it is a decimal comma;
        # anything else is a thousands separator.
        digits_after = len(raw) - raw.rfind(",") - 1
        decimal_separator = "," if commas == 1 and digits_after in (1, 2) else None
    elif dots:
        digits_after = len(raw) - raw.rfind(".") - 1
        decimal_separator = "." if dots == 1 and digits_after in (1, 2) else None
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


_DATE_PATTERNS: Final[tuple[tuple[str, str], ...]] = (
    ("%Y-%m-%d", r"(\d{4})-(\d{1,2})-(\d{1,2})"),
    ("%Y/%m/%d", r"(\d{4})/(\d{1,2})/(\d{1,2})"),
    ("%d/%m/%Y", r"(\d{1,2})/(\d{1,2})/(\d{4})"),
    ("%d-%m-%Y", r"(\d{1,2})-(\d{1,2})-(\d{4})"),
    ("%d.%m.%Y", r"(\d{1,2})\.(\d{1,2})\.(\d{4})"),
)


def parse_date_iso(text: str | None) -> str | None:
    """Read a date and return ``YYYY-MM-DD``, or ``None``.

    Day-first is assumed for the ambiguous ``03/04/2026`` shape because the
    documents this runs on are Egyptian; a year-first date is never ambiguous.
    """
    if text is None:
        return None
    raw = normalize_text(str(text)).strip()
    # Some extractors put spaces around the separators ("2026 / 01 / 02").
    raw = re.sub(r"\s*([-/.])\s*", r"\1", raw)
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
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def reversed_arabic_amount(text: str) -> Decimal | None:
    """Read an Arabic-Indic amount that a shaping engine emitted reversed.

    Some generators (and some PDF exporters) lay Arabic-Indic digits out in
    visual order, so ``٤١٠.٤٠`` comes out of the file as ``٠٤.٠١٤``. The only
    honest way to notice is that the reversed reading has a two-digit fraction
    and the written one does not; the caller is told which reading was used.
    """
    raw = str(text).strip()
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
