"""Dates read the way the document wrote them, with the ambiguity kept.

An Egyptian invoice writes 25/01/2026 and means 25 January. A form filled by a
American system writes 01/25/2026. A file that writes 02/01/2026 means one of
two dates, and no amount of context inside that cell decides which: the reader
returns both, records the ambiguity, and the caller's declared policy picks.

The Hijri date is shown beside the Gregorian one, never used in a calculation:
the month depends on sighting, and a report that computed with a Hijri date
would be off by a day or two without saying so.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from omni.normalization.reasons import message_ar
from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import normalize_digits, parse_date_text, strip_diacritics
from omni.values.temporal import HijriConversion

HIJRI_MONTHS_AR: Final[tuple[str, ...]] = (
    "محرم",
    "صفر",
    "ربيع الأول",
    "ربيع الآخر",
    "جمادى الأولى",
    "جمادى الآخرة",
    "رجب",
    "شعبان",
    "رمضان",
    "شوال",
    "ذو القعدة",
    "ذو الحجة",
)


@dataclass(frozen=True, slots=True)
class DateNormalization:
    """A written date, the reading, the other reading, and the trail."""

    original: str
    value: date | None
    trace: NormalizationTrace
    candidates: tuple[date, ...] = ()
    ambiguous: bool = False
    hijri: str | None = None
    code: str | None = None
    reason_ar: str = ""

    @property
    def ok(self) -> bool:
        """True when exactly one date was read."""
        return self.value is not None

    def explain_ar(self) -> str:
        """The Arabic explanation, including both readings when it is ambiguous."""
        if self.value is not None:
            lines = [f"قُرئ التاريخ {self.value.isoformat()} من «{self.original}»."]
            if self.hijri:
                lines.append(f"بالهجري: {self.hijri} (للعرض فقط، ولا يدخل حسابًا).")
            return "\n".join(lines)
        if self.ambiguous:
            readings = " أو ".join(item.isoformat() for item in self.candidates)
            return f"{self.reason_ar}. القراءتان: {readings}."
        return self.reason_ar

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "value": None if self.value is None else self.value.isoformat(),
            "candidates": [item.isoformat() for item in self.candidates],
            "ambiguous": self.ambiguous,
            "hijri": self.hijri,
            "code": self.code,
            "trace": self.trace.to_dict(),
        }


def hijri_display(day: date) -> str:
    """The Umm al-Qura Hijri date as Arabic text, for display only."""
    year, month, day_of_month = HijriConversion.to_hijri_umm_al_qura(day)
    return f"{day_of_month} {HIJRI_MONTHS_AR[month - 1]} {year}"


def _shape(text: str) -> str:
    """Which written shape the date has, so the right rule is recorded."""
    stripped = text.strip()
    if stripped[:4].isdigit() and stripped[4:5] in {"-", "/"}:
        return "iso"
    if any(character.isalpha() for character in stripped):
        return "named"
    if any(character.isdigit() for character in stripped):
        return "numeric"
    return "none"


def _ambiguous_date_sentence(original: str, candidates: tuple[date, ...]) -> str:
    """The refusal with both dates written out, and the two ways to settle it.

    ``message_ar`` for OMNI-NRM-014 says the date reads two ways and no policy was
    declared, and stops there. A user holding a client file written ``03/12/2026``
    is left to work out which two days are meant and what to change, so the
    sentence names them, the same way the number caveat names both readings.
    """
    written = " و".join(item.isoformat() for item in candidates[:2])
    return (
        f"التاريخ «{original}» ملتبس: بيتقرا {written}. "
        "حدّد ترتيب اليوم والشهر للمشروع (يوم أولًا أو شهر أولًا)، "
        "أو اكتب الشهر بالاسم زي «٣ ديسمبر ٢٠٢٦»."
    )


def read_date(
    value: str | None,
    *,
    day_first: bool | None = None,
    with_hijri: bool = False,
) -> DateNormalization:
    """Read one written date and keep the trail of the reading."""
    original = "" if value is None else str(value)
    reading = parse_date_text(original, day_first=day_first)
    builder = TraceBuilder(original)
    builder.apply("N-AR-04", strip_diacritics)
    builder.apply("N-AR-10", normalize_digits)

    shape = _shape(builder.current)
    if not original.strip():
        builder.note("N-DT-01")
        trace = builder.finish()
        return DateNormalization(
            original=original,
            value=None,
            trace=trace,
            code="OMNI-NRM-015",
            reason_ar=message_ar("OMNI-NRM-015"),
        )
    if reading.ambiguous:
        readings = " | ".join(item.isoformat() for item in reading.candidates)
        builder.apply("N-DT-04", lambda _text: readings)
        trace = builder.finish()
        return DateNormalization(
            original=original,
            value=None,
            trace=trace,
            candidates=reading.candidates,
            ambiguous=True,
            code="OMNI-NRM-014",
            reason_ar=_ambiguous_date_sentence(original, reading.candidates),
        )
    rule_id = {"iso": "N-DT-01", "named": "N-DT-02", "numeric": "N-DT-03"}.get(shape)
    if reading.value is None:
        builder.note(rule_id or "N-DT-01")
        trace = builder.finish()
        return DateNormalization(
            original=original,
            value=None,
            trace=trace,
            code="OMNI-NRM-013",
            reason_ar=message_ar("OMNI-NRM-013"),
        )
    iso = reading.value.isoformat()
    builder.apply(rule_id or "N-DT-01", lambda _text: iso)
    hijri = None
    if with_hijri:
        hijri = hijri_display(reading.value)
        builder.apply("N-DT-05", lambda _text: hijri)
    return DateNormalization(
        original=original,
        value=reading.value,
        trace=builder.finish(),
        hijri=hijri,
    )
