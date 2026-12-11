"""Locale-aware parsing of numbers and dates.

A cell containing ``1.234,56`` is 1234.56 in Cairo and 1.23456 in New York. The
engine never guesses silently: it scores the candidate locales against the
actual cells of the column and records which one it used and how confident it
is, so the reader of the report can disagree with a specific number.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Final

from omni.values.text import fold_digits

_SPACES: Final[re.Pattern[str]] = re.compile(r"[\s\u00a0\u200f\u200e\u202f]+")
_PARENS: Final[re.Pattern[str]] = re.compile(r"^\((.*)\)$")
_STRIP_CHARS: Final[str] = "%\u066a\u2030$\u20ac\u00a3"


@dataclass(frozen=True, slots=True)
class LocaleProfile:
    """How one locale writes numbers and dates."""

    name: str
    decimal_sep: str
    thousands_sep: str
    date_formats: tuple[str, ...]
    description: str = ""

    def to_dict(self) -> dict[str, object]:
        """Serialise for the report."""
        return {
            "name": self.name,
            "decimal_sep": self.decimal_sep,
            "thousands_sep": self.thousands_sep,
            "date_formats": list(self.date_formats),
        }


EN_US: Final[LocaleProfile] = LocaleProfile(
    name="en_US",
    decimal_sep=".",
    thousands_sep=",",
    date_formats=("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%m-%d-%Y"),
    description="1,234.56 / 12/31/2026",
)

AR_EG: Final[LocaleProfile] = LocaleProfile(
    name="ar_EG",
    decimal_sep=".",
    thousands_sep=",",
    date_formats=("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"),
    description="1,234.56 with Arabic-Indic digits accepted / 31/12/2026",
)

EURO: Final[LocaleProfile] = LocaleProfile(
    name="eu",
    decimal_sep=",",
    thousands_sep=".",
    date_formats=("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"),
    description="1.234,56 / 31.12.2026",
)

PROFILES: Final[tuple[LocaleProfile, ...]] = (EN_US, AR_EG, EURO)


#: The Arabic decimal and thousands separators. A file written on an Egyptian
#: system says ١٢٣٤٫٥٦, and no locale profile knows those two code points, so
#: they are folded to "." and "," before any profile is applied.
_ARABIC_SEPARATORS: Final[dict[str, str]] = {"\u066b": ".", "\u066c": ","}


def clean_numeric_text(text: str) -> str:
    """Normalise digits, the Arabic separators and spacing before parsing."""
    folded = fold_digits(text)
    for source, target in _ARABIC_SEPARATORS.items():
        folded = folded.replace(source, target)
    return _SPACES.sub("", folded).strip()


def parse_number(text: str | None, profile: LocaleProfile) -> Decimal | None:
    """Parse one cell as a number under ``profile``; ``None`` when it is not one."""
    if text is None:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    negative = False
    match = _PARENS.match(raw)
    if match:
        negative = True
        raw = match.group(1)
    for char in _STRIP_CHARS:
        raw = raw.replace(char, "")
    raw = clean_numeric_text(raw)
    if not raw:
        return None
    if raw.endswith("-"):
        negative = True
        raw = raw[:-1]
    if raw.startswith("-"):
        negative = True
        raw = raw[1:]
    elif raw.startswith("+"):
        raw = raw[1:]
    # A value carrying both separators says which one is the decimal: the
    # rightmost. When that contradicts the profile the value is refused instead
    # of guessed, because guessing reads 1.234,56 as 1.23456 — a thousand times
    # too small and reported with no error at all.
    if "," in raw and "." in raw:
        decimal_in_text = "," if raw.rfind(",") > raw.rfind(".") else "."
        if decimal_in_text != profile.decimal_sep:
            return None
    if profile.thousands_sep:
        raw = raw.replace(profile.thousands_sep, "")
    if profile.decimal_sep != ".":
        if raw.count(profile.decimal_sep) > 1:
            return None
        raw = raw.replace(profile.decimal_sep, ".")
    if raw.count(".") > 1:
        return None
    if not raw or any(ch not in "0123456789." for ch in raw):
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return -value if negative else value


def parse_temporal(text: str | None, profile: LocaleProfile) -> date | datetime | None:
    """Parse one cell as a date or datetime under ``profile``."""
    if text is None:
        return None
    raw = fold_digits(str(text).strip())
    if not raw:
        return None
    for fmt in profile.date_formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    # بلا ثواني كمان: «2026-01-16 10:30» وقت صحيح، وكان بيرجع فراغ في عمود
    # تاريخ ووقت لأن كل الصيغ بتطلب الثواني.
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
    ):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def parse_boolean(text: str) -> bool | None:
    """Parse common boolean spellings, including Arabic yes/no."""
    lowered = str(text).strip().lower()
    if lowered in {"true", "yes", "y", "1", "\u0646\u0639\u0645", "\u0635\u062d"}:
        return True
    if lowered in {"false", "no", "n", "0", "\u0644\u0627", "\u062e\u0637\u0623"}:
        return False
    return None


def separator_vote(text: str) -> str | None:
    """Vote for the locale implied by the separators of one numeric-looking text.

    ``1.234,56`` can only be European: the last separator is the decimal one.
    ``7,25`` with two digits after the comma is a European decimal, not seven
    hundred and twenty five. Ambiguous shapes (``1.234``) cast no vote at all,
    because guessing there is exactly how a reader silently multiplies a price
    by a thousand.
    """
    raw = fold_digits(str(text).strip())
    for char in _STRIP_CHARS:
        raw = raw.replace(char, "")
    raw = _SPACES.sub("", raw)
    if not raw or any(ch not in "0123456789.," for ch in raw):
        return None
    dots = raw.count(".")
    commas = raw.count(",")
    if dots and commas:
        return "eu" if raw.rfind(",") > raw.rfind(".") else "en_US"
    if commas:
        if commas == 1:
            digits_after = len(raw) - raw.rfind(",") - 1
            return "eu" if digits_after in (1, 2) else None
        return "en_US"
    if dots:
        if dots == 1:
            digits_after = len(raw) - raw.rfind(".") - 1
            return "en_US" if digits_after in (1, 2) else None
        return "eu"
    return None


def detect_locale(values: Sequence[str]) -> tuple[LocaleProfile, float]:
    """Pick the locale that parses the most values, with its hit ratio."""
    sample = [value for value in values[:200] if str(value).strip()]
    if not sample:
        return EN_US, 0.0
    votes: dict[str, int] = {}
    voted = 0
    for value in sample:
        vote = separator_vote(value)
        if vote is None:
            continue
        votes[vote] = votes.get(vote, 0) + 1
        voted += 1
    if votes and voted:
        winner = max(votes, key=lambda key: votes[key])
        confidence = votes[winner] / voted
        if confidence >= 0.6:
            for profile in PROFILES:
                if profile.name == winner:
                    return profile, confidence
    best = (EN_US, 0.0)
    for profile in PROFILES:
        hits = sum(1 for value in sample if parse_number(value, profile) is not None)
        ratio = hits / len(sample)
        if ratio > best[1]:
            best = (profile, ratio)
    return best
