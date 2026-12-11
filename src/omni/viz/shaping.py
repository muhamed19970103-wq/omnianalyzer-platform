"""Text for charts: Arabic left intact, numbers kept left-to-right.

matplotlib 3.11 shapes and orders Arabic itself, so a label is passed through
unchanged. Measured on this machine: the raw string drew "المبيعات حسب الشهر"
correctly, while pre-shaping it with arabic_reshaper and python-bidi and then
reversing drew "رهشلا بسح تاعيبملا" - the classic double reversal. The helper
stays because it is the one place that decides, and it refuses text that was
already shaped elsewhere (presentation forms), which is the mistake it prevents.

Numbers are the other half: a Latin digit run inside a right-to-left label must
stay left-to-right, so numbers are formatted here with plain digits and a plain
minus sign, never with Arabic-Indic digits.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from omni.format.numbers import number_text as _unified
from omni.viz.models import Integrity

__all__ = [
    "ARABIC_MONTHS",
    "LEFTWARDS",
    "RIGHTWARDS",
    "arabic_month",
    "arrow_for",
    "format_number",
    "has_arabic",
    "integrity_label",
    "shape",
]

#: Arabic block plus the presentation forms the shaper emits.
ARABIC_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

#: Arabic presentation forms (U+FB50..U+FEFF): what a shaper emits. Text that
#: already contains them would be shaped twice by the canvas.
PRESENTATION_FORMS: Final[tuple[tuple[int, int], ...]] = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


#: The arrow an edge or a hierarchy label is written with, and the one that
#: points the same way in a right-to-left run. The bidi algorithm mirrors
#: brackets, not arrows, so a hierarchy label keeps a rightwards glyph and the
#: reader meets an arrow pointing back the way they came.
RIGHTWARDS: Final = "\u2192"
LEFTWARDS: Final = "\u2190"


def arrow_for(text: str) -> str:
    """The arrow that points forward in the direction ``text`` is read in.

    Arabic reads right to left, so the arrow that means "leads to" is the
    leftwards one; a Latin label keeps the rightwards arrow it was written with.
    """
    if has_arabic(text):
        return text.replace(RIGHTWARDS, LEFTWARDS)
    return text


def has_arabic(text: str) -> bool:
    """True when the text contains at least one Arabic letter."""
    return any(any(low <= ord(char) <= high for low, high in ARABIC_RANGES) for char in text)


def shape(text: str, *, direction: str = "rtl") -> str:
    """Hand the canvas the text as written, refusing pre-shaped input.

    ``direction`` is kept in the signature because callers state their intent,
    and because a future canvas without bidi support would have to branch here.
    """
    if direction not in ("rtl", "ltr"):
        raise ValueError(f"direction must be 'rtl' or 'ltr', not {direction!r}")
    if not text:
        return text
    if any(any(low <= ord(char) <= high for low, high in PRESENTATION_FORMS) for char in text):
        raise ValueError(
            "text already contains Arabic presentation forms; shaping it twice reverses it"
        )
    return arrow_for(text) if direction == "rtl" else text


def format_number(value: Decimal | float | int, *, places: int = 2, thousands: bool = True) -> str:
    """رقم على رسم: القاعدة الوحيدة في `omni.format.numbers`.

    الاسم القديم فاضل عشان الرسم بينده عليه؛ الأرقام ونظامها مش هنا.
    """
    return _unified(value, "number", places=places, grouped=thousands)


def integrity_label(integrity: Integrity, *, lang: str = "ar") -> str:
    """The sentence a chart must carry when it aggregated or dropped points.

    Empty when nothing was done to the data: a chart that shows every row has
    nothing to confess.
    """
    parts: list[str] = []
    if integrity.aggregated and integrity.aggregation_labels:
        joined = (
            "، ".join(integrity.aggregation_labels)
            if lang == "ar"
            else ", ".join(integrity.aggregation_labels)
        )
        parts.append(f"مجمَّع: {joined}" if lang == "ar" else f"aggregated: {joined}")
    if integrity.downsampling is not None:
        downsample = integrity.downsampling
        target = format_number(downsample.target_points, places=0)
        source = format_number(downsample.source_points, places=0)
        method = downsample.method.upper()
        arrow = RIGHTWARDS
        if lang == "ar":
            parts.append(arrow_for(f"اختزال {method}: {source} {arrow} {target} نقطة"))
        else:
            parts.append(f"{method} downsampled: {source} {arrow} {target} points")
    if not parts:
        return ""
    return " • ".join(parts)


#: كلمة التجميع زي ما القارئ بيقراها، والاسم بيدخل جوّاها. المفتاح هو اسم
#: الدالة في التعبير (`sum`)، والقيمة جملة فيها `{name}`.
AGGREGATE_WORDS: dict[str, tuple[str, str]] = {
    "sum": ("مجموع {name}", "sum of {name}"),
    "mean": ("متوسط {name}", "average of {name}"),
    "median": ("وسيط {name}", "median of {name}"),
    "min": ("أصغر قيمة في {name}", "smallest value in {name}"),
    "max": ("أكبر قيمة في {name}", "largest value in {name}"),
    "count": ("عدد القيم في {name}", "count of values in {name}"),
    "count_distinct": ("عدد القيم الفريدة في {name}", "distinct values in {name}"),
    "stddev": ("الانحراف المعياري في {name}", "standard deviation of {name}"),
    "var": ("التباين في {name}", "variance of {name}"),
    "p01": ("الشريحة المئوية ١ من {name}", "1st percentile of {name}"),
    "p05": ("الشريحة المئوية ٥ من {name}", "5th percentile of {name}"),
    "p95": ("الشريحة المئوية ٩٥ من {name}", "95th percentile of {name}"),
    "p99": ("الشريحة المئوية ٩٩ من {name}", "99th percentile of {name}"),
}


def aggregate_label(aggregate: object, name: str, *, lang: str = "ar") -> str:
    """جملة التجميع اللي بتتكتب على الرسم: كلمة عربية + اسم العمود.

    التعبير الداخلي `sum(amount)` بيتكتب للآلة، مش للقارئ. الاسم بيجي من
    العمود اللي في الجدول، وكلمة التجميع من المحرك.
    """
    key = getattr(aggregate, "value", aggregate)
    words = AGGREGATE_WORDS.get(str(key))
    if words is None:
        return f"{key}({name})"
    phrase = words[0] if lang == "ar" else words[1]
    return phrase.format(name=name)


#: The Gregorian months as they are written in an Arabic interface.
ARABIC_MONTHS = (
    "يناير",
    "فبراير",
    "مارس",
    "أبريل",
    "مايو",
    "يونيو",
    "يوليو",
    "أغسطس",
    "سبتمبر",
    "أكتوبر",
    "نوفمبر",
    "ديسمبر",
)

#: Eastern Arabic digits, in order, built from their code points so the source
#: carries no look-alike characters.
ARABIC_DIGITS = tuple(chr(code) for code in range(0x0660, 0x066A))

#: A ``YYYY-MM`` label splits into two parts, and a year has twelve months.
MONTH_LABEL_PARTS = 2
MONTHS_IN_YEAR = 12


def arabic_month(month: str) -> str:
    """``2026-10`` as ``أكتوبر 2026``; anything else is returned unchanged.

    A chart drawn in an Arabic interface is read by someone who says أكتوبر, not
    "2026-10", and mixing the two inside one axis label reads as a bug.

    الرقم في الملصق بيمشي على `NUMERALS` زي أي رقم تاني في البرنامج: لاتيني
    (`أكتوبر 2026`) على الشاشة، وعربي-هندي لو المفتاح اتقلب للتقرير المطبوع.
    """
    parts = month.split("-")
    if len(parts) < MONTH_LABEL_PARTS:
        return month
    try:
        number = int(parts[1])
    except ValueError:
        return month
    if not 1 <= number <= MONTHS_IN_YEAR:
        return month
    return f"{ARABIC_MONTHS[number - 1]} {parts[0]}"
