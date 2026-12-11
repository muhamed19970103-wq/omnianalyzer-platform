"""Reading an amount out of the text a document actually printed.

The project's rule is that money is a :class:`~decimal.Decimal` and never a
float, and that rule has to survive contact with a PDF. A statement prints a
number with Arabic-Indic digits and Arabic separators, a spreadsheet cell holds a
float, a supplier writes ``(2,500.00)`` for a credit, and a European export writes
``2.500,00``. This module turns all four into one exact Decimal plus the currency
it named, and refuses the strings it cannot read instead of guessing a number.

The separator rule is stated once and tested, because a silent misreading of
``1.234`` is a wrong figure in a working paper:

* both separators present - the last one is the decimal separator;
* one separator, repeated - every occurrence is a group separator;
* one separator, once, with exactly three digits after it and a non-zero integer
  part - a group separator (``1,234`` is one thousand two hundred thirty four);
* anything else - a decimal separator (``1.5``, ``1.2345``, ``0.500``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Final

from omni.core.exceptions import OmniValueError
from omni.values.money import CURRENCIES
from omni.values.text import fold_digits

#: Separator characters that may stand for a decimal or a group separator.
_ARABIC_DECIMAL: Final[str] = "\u066b"
_ARABIC_GROUP: Final[str] = "\u066c"

#: Characters a number may be wrapped in or spaced with and that carry no value.
#: A zero-width space, a word joiner, an Arabic letter mark and a Mongolian vowel
#: separator are here for the same reason as the direction marks: a PDF or a
#: spreadsheet puts them inside a number and the reader never sees them. Left in,
#: `12\u200b34.56` reads as 12 - a wrong figure with nothing on screen to explain it.
_NOISE: Final[re.Pattern[str]] = re.compile(
    r"[\u00a0\u202f\u200b\u200e\u200f\u202a-\u202e\u2060\u061c\u180e\ufeff']"
)
_NUMBER: Final[re.Pattern[str]] = re.compile(r"[-+\u2212]?\d[\d.,\u066b\u066c]*")

#: A plain space between digit groups is a group separator when three digits follow.
_GROUP_SPACE: Final[re.Pattern[str]] = re.compile(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?:\D|$))")

_PARENTHESISED: Final[re.Pattern[str]] = re.compile(r"^\((.*)\)$")

#: The three readings the separator rule allows.
READINGS: Final[tuple[str, ...]] = ("auto", "grouping", "decimal")

#: A group separator carries exactly this many digits.
_GROUP_DIGITS: Final[int] = 3

#: Currency words and symbols, longest first so «ج.م» wins over «م».
_CURRENCY_WORDS: Final[tuple[tuple[str, str], ...]] = (
    ("ج.م", "EGP"),
    ("جنيهات", "EGP"),
    ("جنيه", "EGP"),
    ("egp", "EGP"),
    ("us$", "USD"),
    ("دولار", "USD"),
    ("usd", "USD"),
    ("$", "USD"),
    ("يورو", "EUR"),
    ("eur", "EUR"),
    ("€", "EUR"),
    ("ر.س", "SAR"),
    ("ريال", "SAR"),
    ("sar", "SAR"),
    ("درهم", "AED"),
    ("aed", "AED"),
    ("دينار", "KWD"),
    ("kwd", "KWD"),
    ("ين", "JPY"),
    ("jpy", "JPY"),
    ("¥", "JPY"),
)
#: The currency words, as one pattern, so what is left after the number can be read.
_CURRENCY_NOISE: Final[re.Pattern[str]] = re.compile(
    "|".join(re.escape(word) for word, _code in _CURRENCY_WORDS), re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class AmountReading:
    """One amount as printed, as an exact decimal, with the currency it named."""

    amount: Decimal
    currency: str
    raw: str

    def __post_init__(self) -> None:
        """Refuse a reading that smuggled a float or an unknown currency in."""
        if not isinstance(self.amount, Decimal):
            raise OmniValueError(
                "an amount reading must hold a Decimal",
                code="OMNI-XSRC-011",
                context={"type": type(self.amount).__name__, "raw": self.raw},
            )
        if self.currency and self.currency not in CURRENCIES:
            raise OmniValueError(
                f"unknown currency {self.currency!r}",
                code="OMNI-XSRC-012",
                context={"raw": self.raw, "known": sorted(CURRENCIES)},
            )

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view; the amount is a string so nothing rounds it."""
        return {"amount": format(self.amount, "f"), "currency": self.currency, "raw": self.raw}


def detect_currency(text: str) -> str:
    """The ISO code the text names, or an empty string when it names none."""
    folded = fold_digits(text).lower()
    for word, code in _CURRENCY_WORDS:
        if word in folded:
            return code
    return ""


def _strip_noise(text: str) -> str:
    """Drop the spaces and direction marks a PDF leaves inside a number.

    A space between digit groups is a group separator, not the end of the number:
    `1 234.56` is one thousand two hundred thirty four, and reading it as 1 is the
    kind of quiet wrong figure this module exists to prevent.
    """
    spaced = _GROUP_SPACE.sub("", text)
    return _NOISE.sub("", spaced).replace(_ARABIC_DECIMAL, ".").replace(_ARABIC_GROUP, ",")


def _sign(text: str) -> tuple[bool, str]:
    """Whether the value is negative, and the text without its sign or brackets."""
    body = text.strip()
    bracketed = _PARENTHESISED.match(body)
    if bracketed:
        return True, bracketed.group(1)
    negative = False
    signs = 0
    while body[:1] in {"-", "\u2212", "+"} or body[-1:] in {"-", "\u2212"}:
        signs += 1
        if signs > 1:
            raise OmniValueError(
                "the value carries more than one sign, so it is not one number",
                code="OMNI-XSRC-010",
                context={"text": text},
            )
        if body[:1] == "+":
            body = body[1:]
        elif body[:1] in {"-", "\u2212"}:
            negative = not negative
            body = body[1:]
        else:
            # A trailing minus is how a ledger prints a credit: `1234.56-` is negative.
            negative = not negative
            body = body[:-1]
    return negative, body


def _decimal_token(token: str, grouping: str) -> str:
    """Turn a printed number into a string :class:`Decimal` reads exactly."""
    if grouping not in READINGS:
        raise OmniValueError(
            f"grouping must be one of {READINGS}",
            code="OMNI-XSRC-013",
            context={"grouping": grouping},
        )
    sign = ""
    if token[:1] in {"+", "-"}:
        sign, token = token[0], token[1:]
    has_comma, has_dot = "," in token, "." in token
    if has_comma and has_dot:
        decimal = "," if token.rfind(",") > token.rfind(".") else "."
        group = "." if decimal == "," else ","
        return sign + token.replace(group, "").replace(decimal, ".")
    if not (has_comma or has_dot):
        return sign + token
    separator = "," if has_comma else "."
    head, _, tail = token.rpartition(separator)
    if token.count(separator) > 1:
        groups = token.split(separator)
        if any(len(group) != _GROUP_DIGITS for group in groups[1:]):
            raise OmniValueError(
                "the separator repeats without three digits between them, so the "
                "value is not one number",
                code="OMNI-XSRC-010",
                context={"token": token},
            )
        return sign + token.replace(separator, "")
    looks_grouped = len(tail) == _GROUP_DIGITS and head not in {"", "0"}
    if grouping == "grouping" or (grouping == "auto" and looks_grouped):
        return sign + token.replace(separator, "")
    return sign + f"{head}.{tail}"


def parse_amount(text: str, *, currency: str = "", grouping: str = "auto") -> AmountReading:
    """Read one amount out of ``text``, exactly, or raise.

    ``currency`` is the fallback when the text names none, which is the case for a
    bare spreadsheet cell whose column header carried the currency.
    """
    if not isinstance(text, str):
        raise OmniValueError(
            "the value is not text, so it cannot be read as an amount",
            code="OMNI-XSRC-010",
            context={"type": type(text).__name__, "text": repr(text)[:80]},
        )
    raw = text
    cleaned = _strip_noise(text)
    negative, body = _sign(cleaned)
    match = _NUMBER.search(body)
    if match is None:
        raise OmniValueError(
            "no number found in the value",
            code="OMNI-XSRC-010",
            context={"text": raw},
        )
    leftover = _CURRENCY_NOISE.sub("", body[: match.start()] + body[match.end() :])
    leftover = leftover.replace("(", "").replace(")", "")
    if leftover.strip():
        raise OmniValueError(
            "the value carries something beside the number, so reading it would "
            "drop part of the cell",
            code="OMNI-XSRC-010",
            context={"text": raw, "leftover": leftover.strip()[:40]},
        )
    token = _decimal_token(match.group(0), grouping)
    try:
        amount = Decimal(token)
    except InvalidOperation as exc:
        raise OmniValueError(
            "cannot read the value as a decimal amount",
            code="OMNI-XSRC-010",
            context={"text": raw, "token": token},
        ) from exc
    if negative:
        amount = -amount
    code = detect_currency(raw) or currency.strip().upper()
    if code and code not in CURRENCIES:
        raise OmniValueError(
            f"unknown currency {code!r}",
            code="OMNI-XSRC-012",
            context={"text": raw, "known": sorted(CURRENCIES)},
        )
    return AmountReading(amount=amount, currency=code, raw=raw)


def amount_key(amount: Decimal, currency: str = "") -> str:
    """A string two equal amounts share whatever scale they were printed at."""
    return f"{currency.strip().upper()}:{format(amount.normalize(), 'f')}"


def amounts_agree(left: Decimal, right: Decimal, tolerance: Decimal = Decimal("0.01")) -> bool:
    """Whether two amounts are the same money within a stated tolerance."""
    return abs(left - right) <= tolerance


def format_amount(amount: Decimal, currency: str = "") -> str:
    """The amount as a plain decimal string with its code, never in exponent form."""
    text = format(amount, "f")
    return f"{text} {currency}".strip()
