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

from omni.viz.models import Integrity

__all__ = [
    "ARABIC_MONTHS",
    "arabic_month",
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
    return text


def format_number(value: Decimal | float | int, *, places: int = 2, thousands: bool = True) -> str:
    """A Latin-digit number for a chart label, with a plain minus sign."""
    if isinstance(value, Decimal):
        quantised = value.quantize(Decimal(1).scaleb(-places)) if places else value
        text = f"{quantised:,}" if thousands else f"{quantised}"
    else:
        text = f"{value:,.{places}f}" if thousands else f"{value:.{places}f}"
    return text.replace("\u2212", "-")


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
        if lang == "ar":
            parts.append(f"اختزال {downsample.method.upper()}: {source} → {target} نقطة")
        else:
            parts.append(f"{downsample.method.upper()} downsampled: {source} → {target} points")
    if not parts:
        return ""
    return " • ".join(parts)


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


def to_arabic_digits(text: str) -> str:
    """A string's Western digits rewritten in Eastern Arabic digits.

    الاسم `to_arabic_digits` مش `arabic_digits`: كان فيه دالة تانية بنفس الاسم
    في `omni.branding.counts` بتاخد int، فأي ملف بيستورد الاسم كان ممكن ياخد
    التانية. الاتنين مختلفين، فالاسمين مختلفين.
    """
    return "".join(
        ARABIC_DIGITS[int(character)] if character.isdigit() else character for character in text
    )


def arabic_month(month: str) -> str:
    """``2026-10`` as ``أكتوبر ٢٠٢٦``; anything else is returned unchanged.

    A chart drawn in an Arabic interface is read by someone who says أكتوبر, not
    "2026-10", and mixing the two inside one axis label reads as a bug.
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


#: الاسم القديم، محفوظ عشان أي مستورد قديم ما يتكسرش.
arabic_digits = to_arabic_digits  # deprecated: use to_arabic_digits
