"""Reading a written number as an exact Decimal, and saying how it was read.

A number in an Arabic document can carry three digit sets, two decimal
separators, a thousands separator that is a comma, a point, a space or a
non-breaking space, a minus sign that is a hyphen or U+2212, a negative written
between parentheses or with a trailing sign, and a percent sign. Every one of
those is a decision, so every one is recorded in the trace.

Two rules keep the reader honest:

* it never returns a plausible number it could not read — it returns ``None``
  with a code and an Arabic sentence;
* when a separator could be thousands or decimal (``1.234``), it says so, gives
  both readings, and lets the caller declare the hint.

The parsing lives here, not in the extraction layer, because normalization is
the layer that owns number reading: an extractor calls this module, and nothing
in this module imports the extractor.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from omni.normalization.reasons import message_ar
from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import (
    INVISIBLES,
    NormalizationError,
    normalize_currency,
    normalize_digits,
)

#: A tail of one or two digits after the last mark is a decimal part.
MAX_DECIMAL_PLACES: Final[int] = 2
#: Three digits after a lone mark is the ambiguous case: 1.234 can be 1234 or
#: 1.234, so the reader keeps the more likely value and reports the other.
AMBIGUOUS_TAIL_DIGITS: Final[int] = 3
#: One occurrence of a mark; two or more means every one of them groups.
SINGLE_OCCURRENCE: Final[int] = 1
#: A number is grouped only when a mark splits it into at least two groups.
MIN_GROUPS: Final[int] = 2
#: A thousands group holds exactly three digits; anything else is a broken shape.
GROUP_SIZE: Final[int] = 3
#: A percent reading is checked against the full hundred, never against 1.
PERCENT_FULL: Final[Decimal] = Decimal(100)

#: Currency words and symbols that can sit beside an amount, longest first so
#: that "ج.م" wins over "جم" and "ر.س" over "ريال".
CURRENCY_TOKENS: Final[tuple[str, ...]] = (
    "جنيه مصري",
    "دينار كويتي",
    "دينار",
    "جنيه",
    "ريال",
    "درهم",
    "دولار",
    "يورو",
    "ج.م",
    "ر.س",
    "د.إ",
    "د.ك",
    "د.ب",
    "د.أ",
    "د.ت",
    "د.ج",
    "د.م",
    "د.ل",
    "ر.ق",
    "ر.ع",
    "ر.ي",
    "ل.س",
    "دينار بحريني",
    "دينار أردني",
    "دينار عراقي",
    "دينار ليبي",
    "دينار تونسي",
    "دينار جزائري",
    "ريال قطري",
    "ريال عماني",
    "ريال يمني",
    "درهم إماراتي",
    "درهم مغربي",
    "جنيه سوداني",
    "ليرة سورية",
    "ليرة لبنانية",
    "KD",
    "KWD",
    "BHD",
    "JOD",
    "QAR",
    "OMR",
    "TND",
    "DZD",
    "MAD",
    "IQD",
    "LYD",
    "YER",
    "SYP",
    "LBP",
    "SDG",
    "EGP",
    "USD",
    "EUR",
    "SAR",
    "AED",
    "GBP",
    "KWD",
    "JOD",
    "$",
    "€",
    "£",
)

PERCENT_MARKS: Final[tuple[str, ...]] = ("%", "٪", "percent", "pct", "بالمئة", "في المئة")
MINUS_SIGNS: Final[tuple[str, ...]] = ("-", "\u2212", "\u2013", "\u2014")
GROUP_MARKS: Final[str] = " '\u00a0\u202f"
#: The code a reading carries when its separator could be thousands or decimal.
#: ``ambiguous_thousands_separator`` in the report and in the trace.
AMBIGUOUS_SEPARATOR_CODE: Final[str] = "OMNI-NRM-018"
#: One digit, one mark, three digits: "1.234" reads as 1234 or as 1.234, and
#: "1,234" the same way. Only a known decimal mark settles it, and a reading with
#: a declared hint carries no caveat at all. "12,345" and "12.345" are not in the
#: pattern: 12.345 as a decimal is not a number any market writes, so the
#: thousands reading is the decisive one there (owner's decision, ١٠ ديسمبر ٢٠٢٦).
AMBIGUOUS: Final[re.Pattern[str]] = re.compile(r"^\d[.,]\d{3}$")
_CURRENCY_PATTERN: Final[re.Pattern[str]] = re.compile(
    "|".join(re.escape(token) for token in CURRENCY_TOKENS), re.IGNORECASE
)
_DIGITS: Final[re.Pattern[str]] = re.compile(r"^\d+$")


@dataclass(frozen=True, slots=True)
class NumberReading:
    """A number as written, the exact value read, and how it was read."""

    original: str
    value: Decimal | None
    trace: NormalizationTrace
    percent: bool = False
    currency: str | None = None
    alternative: Decimal | None = None
    code: str | None = None
    reason_ar: str = ""
    note_code: str | None = None
    note_ar: str = ""

    @property
    def ok(self) -> bool:
        """True when a value was read."""
        return self.value is not None

    def as_fraction(self) -> Decimal | None:
        """The value as a fraction of one, only for a value written as a percentage."""
        if self.value is None or not self.percent:
            return None
        return self.value / Decimal(100)

    def explain_ar(self) -> str:
        """The Arabic explanation: what was read, and any caveat."""
        lines = []
        if self.ok:
            lines.append(f"قُرئ الرقم {self.value} من «{self.original}».")
            if self.percent:
                lines.append("الرقم مكتوب كنسبة مئوية، ولم يُقسم على 100 تلقائيًا.")
            if self.note_ar:
                lines.append(self.note_ar)
        else:
            lines.append(self.reason_ar)
        detail = self.trace.explain_ar()
        if detail:
            lines.append(detail)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "value": None if self.value is None else str(self.value),
            "percent": self.percent,
            "currency": self.currency,
            "alternative": None if self.alternative is None else str(self.alternative),
            "code": self.code,
            "note_code": self.note_code,
            "trace": self.trace.to_dict(),
        }


def _strip_currency(text: str) -> str:
    return _CURRENCY_PATTERN.sub(" ", text)


def _currency_in(text: str) -> str | None:
    """The currency token written in the text, when one is written."""
    found = _CURRENCY_PATTERN.search(text)
    return None if found is None else found.group(0)


def _strip_percent(text: str) -> tuple[str, bool]:
    lowered = text.lower()
    for mark in PERCENT_MARKS:
        if mark in lowered:
            cut = lowered.rindex(mark)
            return (text[:cut] + text[cut + len(mark) :]).strip(), True
    return text, False


def _strip_parentheses(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    for opening, closing in (("(", ")"), ("[", "]")):
        if stripped.startswith(opening) and stripped.endswith(closing):
            return stripped[1:-1].strip(), True
    return text, False


def _strip_trailing_minus(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    if stripped and stripped[-1] in MINUS_SIGNS:
        return stripped[:-1].strip(), True
    return text, False


def _strip_leading_minus(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    if stripped and stripped[0] in MINUS_SIGNS:
        return stripped[1:].strip(), True
    return text, False


def parse_decimal(text: object, *, decimal_hint: str | None = None) -> Decimal | None:
    """Read a separator-laden digit string, or return ``None``.

    The rule without a hint is the only one that reads both a European invoice
    and an English one: the separator that appears last is the decimal one. A
    single dot with exactly three digits after it is read as thousands and
    reported as ambiguous by the caller, which keeps the value and the doubt.
    """
    # خلية فاضية أو رقم متخزّن كرقم بيوصل هنا مش نص. قبل كده كان بيطلع
    # `AttributeError` من `_clean` — انهيار وسط قراءة ملف بدل رفض مفهوم.
    # التوقيع `object` مش `str` عشان الحارس ده يبقى ممكن: خلية الـExcel بترجّع
    # `float`/`None`، والـtype checker بيشوف الشرط على `str` مستحيل.
    if not isinstance(text, str):
        return None
    cleaned = _clean(text)
    if not cleaned:
        return None
    # نفس القاعدة: علامة بتتكرر لازم تجمّع تلات خانات، وإلا `1.2.3` بتتقرا 123.
    for mark_sep in (".", ","):
        other = "," if mark_sep == "." else "."
        if cleaned.count(mark_sep) > 1 and other not in cleaned:
            groups = cleaned.split(mark_sep)[1:]
            if any(len(group) != GROUP_SIZE for group in groups):
                return None
    mark = decimal_mark(cleaned, decimal_hint=decimal_hint)
    if mark is None:
        return _to_decimal(cleaned.replace(".", "").replace(",", ""), "")
    return _read_with_hint(cleaned, mark)


def _clean(text: str) -> str:
    """Fold the Arabic separators and drop every thousands mark."""
    cleaned = text.replace("٫", ".").replace("٬", ",").strip()
    for mark in GROUP_MARKS:
        cleaned = cleaned.replace(mark, " ")
    return cleaned.replace(" ", "")


def decimal_mark(cleaned: str, *, decimal_hint: str | None = None) -> str | None:
    """Which mark in ``cleaned`` is the decimal one, under the reading rules.

    The decision lives in one place so the reader and the grouping check cannot
    drift apart: the value and the doubt about its shape are judged by the same
    rule. ``None`` means every mark is a thousands mark.
    """
    if decimal_hint is not None:
        return decimal_hint if decimal_hint in cleaned else None
    last_dot = cleaned.rfind(".")
    last_comma = cleaned.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        return "." if last_dot > last_comma else ","
    if last_dot < 0 and last_comma < 0:
        return None
    separator = "." if last_dot >= 0 else ","
    if cleaned.count(separator) > SINGLE_OCCURRENCE:
        return None
    digits_after = len(cleaned) - cleaned.rfind(separator) - 1
    if digits_after == 0:
        return None
    # Three digits after a lone mark is the ambiguous case, and it is a thousands
    # mark only when what stands before it could be a thousands group at all.
    # "1234.567" and "0.125" were read as 1234567 and 125: a thousandfold error on
    # a rate, with nothing in the reading to say so. No one writes 1234.567 for a
    # million, or 0.125 for a hundred and twenty five.
    ambiguous = digits_after <= MAX_DECIMAL_PLACES or digits_after > AMBIGUOUS_TAIL_DIGITS
    before = cleaned[: cleaned.rfind(separator)]
    return separator if ambiguous or not _group_shaped(before) else None


def _group_shaped(digits: str) -> bool:
    """True when ``digits`` could be the integer side of a thousands grouping."""
    if not digits or not _DIGITS.match(digits) or digits == "0":
        return False
    if len(digits) > GROUP_SIZE:
        return False
    return not (len(digits) > 1 and digits.startswith("0"))


def grouping_is_broken(cleaned: str, *, decimal_hint: str | None = None) -> bool:
    """True when the digits are grouped in something other than threes.

    ``1.234.5`` and ``1,2,3`` are read as 12345 by every reader that just drops
    the marks. The value is still the value, but the shape is not a valid
    thousands grouping, so the reading carries a caveat instead of passing as
    clean.
    """
    mark = decimal_mark(cleaned, decimal_hint=decimal_hint)
    integer_part = cleaned if mark is None else cleaned[: cleaned.rfind(mark)]
    groups = re.split(r"[.,'\u00a0\u202f]", integer_part)
    if len(groups) < MIN_GROUPS:
        return False
    return not all(len(group) == GROUP_SIZE for group in groups[1:]) or not (
        1 <= len(groups[0]) <= GROUP_SIZE
    )


def _read_with_hint(cleaned: str, separator: str) -> Decimal | None:
    """Read with a declared decimal separator; every other mark is a group mark."""
    index = cleaned.rfind(separator)
    integer_part = cleaned[:index]
    fraction = cleaned[index + 1 :]
    for mark in (".", ","):
        if mark != separator:
            integer_part = integer_part.replace(mark, "")
    return _to_decimal(integer_part, fraction)


def _to_decimal(integer_part: str, fraction: str) -> Decimal | None:
    if not integer_part and not fraction:
        return None
    if integer_part and not _DIGITS.match(integer_part):
        return None
    if fraction and not _DIGITS.match(fraction):
        return None
    candidate = f"{integer_part or '0'}.{fraction}" if fraction else (integer_part or "0")
    try:
        return Decimal(candidate)
    except InvalidOperation:
        return None


def _canonical(parsed: Decimal) -> Callable[[str], str]:
    """The step that turns the cleaned text into the exact value."""
    return lambda _text: str(parsed)


def _known_currency(token: str | None) -> str | None:
    """The ISO code of a currency token, or ``None`` when it is not a currency."""
    if token is None:
        return None
    try:
        return normalize_currency(token)
    except NormalizationError:
        return None


def _caveat(
    *,
    cleaned: str,
    decimal_hint: str | None,
    parsed: Decimal,
    alternative: Decimal | None,
    is_percent: bool,
    currency_token: str | None,
    currency_code: str | None,
) -> tuple[str | None, str]:
    """The one caveat the reading carries, in the order the doubt matters.

    A currency word that is not a currency is the widest doubt, then a value
    that reads two ways, then a grouping that is not threes, then a percentage
    outside 0..100. One code, so a screen shows one sentence, not four.
    """
    code: str | None = None
    if currency_token is not None and currency_code is None:
        code = "OMNI-NRM-011"
    if alternative is not None:
        code = "OMNI-NRM-018"
    if code is None and grouping_is_broken(cleaned, decimal_hint=decimal_hint):
        code = "OMNI-NRM-019"
    if is_percent and (parsed < 0 or parsed > PERCENT_FULL):
        code = "OMNI-NRM-016"
    return code, "" if code is None else message_ar(code)


def _alternative_reading(cleaned: str, parsed: Decimal) -> Decimal | None:
    """The other reading of an ambiguous number, or ``None`` when there is none."""
    for hint in (".", ","):
        other = parse_decimal(cleaned, decimal_hint=hint)
        if other is not None and other != parsed:
            return other
    return None


def _ambiguous_sentence(original: str, parsed: Decimal, alternative: Decimal) -> str:
    """The caveat with both readings written out.

    A caveat that only says "this could read two ways" leaves the user to do the
    arithmetic on their own money. The owner asked for the two values in the
    message, and for the sentence to say what to change.
    """
    return (
        f"«{original}» بتتقرا {parsed} وبتتقرا {alternative}: فاصل واحد وبعده ٣ أرقام، "
        "فالشكل يصلح آلاف ويصلح علامة عشرية. راجع إعداد الفاصلة العشرية للمشروع، "
        "أو اكتب القيمة بشكل يوضّح الفاصل."
    )


def read_number(value: str | None, *, decimal_hint: str | None = None) -> NumberReading:
    """Read one written number, recording every decision that shaped it."""
    original = "" if value is None else str(value)
    builder = TraceBuilder(original)

    builder.apply("N-AR-02", lambda text: INVISIBLES.sub("", text))
    builder.apply("N-AR-10", normalize_digits)

    currency_token = _currency_in(builder.current)
    builder.apply("N-NUM-05", _strip_currency)

    _without_percent, is_percent = _strip_percent(builder.current)
    if is_percent:
        builder.apply("N-NUM-04", lambda text: _strip_percent(text)[0])

    _without_parens, parenthesised = _strip_parentheses(builder.current)
    if parenthesised:
        builder.apply("N-NUM-02", lambda text: _strip_parentheses(text)[0])

    _without_trailing, trailing_minus = _strip_trailing_minus(builder.current)
    if trailing_minus:
        builder.apply("N-NUM-03", lambda text: _strip_trailing_minus(text)[0])

    _without_leading, leading_minus = _strip_leading_minus(builder.current)
    if leading_minus:
        builder.apply("N-NUM-03", lambda text: _strip_leading_minus(text)[0])

    negative = parenthesised or trailing_minus or leading_minus
    cleaned_text = builder.current.strip()
    ambiguous = AMBIGUOUS.match(cleaned_text) is not None and decimal_hint is None
    parsed = parse_decimal(cleaned_text, decimal_hint=decimal_hint)
    if parsed is not None and negative:
        parsed = -abs(parsed)
    if parsed is None:
        builder.note("N-NUM-01")
    else:
        builder.apply("N-NUM-01", _canonical(parsed))

    trace = builder.finish()
    currency_code = _known_currency(currency_token)
    note_code: str | None = None
    note_ar = ""
    if currency_token is not None and currency_code is None:
        note_code = "OMNI-NRM-011"
        note_ar = message_ar(note_code)

    if parsed is None:
        empty = not original.strip()
        code = "OMNI-NRM-015" if empty else "OMNI-NRM-010"
        return NumberReading(
            original=original,
            value=None,
            trace=trace,
            percent=is_percent,
            currency=currency_code,
            code=code,
            reason_ar=message_ar(code),
            note_code=note_code,
            note_ar=note_ar,
        )

    alternative = _alternative_reading(cleaned_text, parsed) if ambiguous else None

    note_code, note_ar = _caveat(
        cleaned=cleaned_text,
        decimal_hint=decimal_hint,
        parsed=parsed,
        alternative=alternative,
        is_percent=is_percent,
        currency_token=currency_token,
        currency_code=currency_code,
    )
    if note_code == AMBIGUOUS_SEPARATOR_CODE and alternative is not None:
        note_ar = _ambiguous_sentence(original, parsed, alternative)

    return NumberReading(
        original=original,
        value=parsed,
        trace=trace,
        percent=is_percent,
        currency=currency_code,
        alternative=alternative,
        note_code=note_code,
        note_ar=note_ar,
    )


def read_rate(value: str | None) -> NumberReading:
    """Read a percentage as a number between 0 and 100, keeping the percent flag."""
    return read_number(value)
