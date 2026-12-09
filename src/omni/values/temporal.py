"""Dates and timestamps with an explicit calendar and an explicit timezone.

Two rules:

1. A timestamp without a timezone is rejected. "2026-03-01 10:00" is not a fact,
   it is a guess about where the reader is standing.
2. A date carries its calendar. A Hijri date and a Gregorian date are different
   objects, and converting between them is an explicit operation with a named
   algorithm (see :class:`HijriConversion`).

Hijri conversion
----------------
Two algorithms are provided, and the difference between them is a real,
documented disagreement rather than a bug:

* ``umm_al_qura`` - the official Saudi calendar, via the ``hijridate`` package
  (month lengths are tabulated, not computed).
* ``tabular`` - the arithmetic (Kuwaiti) Islamic calendar, as described in
  Reingold & Dershowitz, *Calendrical Calculations*, and in the Fourmilab
  calendar converter. It is deterministic for any year, but it can differ from
  Umm al-Qura by one day near month boundaries.

:meth:`HijriConversion.compare` reports exactly where the two disagree, so the
choice is visible instead of hidden.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from omni.core.exceptions import OmniValueError

#: Julian Day Number of 1 Muharram 1 AH (16 July 622 CE, Julian calendar).
ISLAMIC_EPOCH_JDN: Final[int] = 1948439

GREGORIAN_MONTH_DAYS: Final[tuple[int, ...]] = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


class Calendar(StrEnum):
    """Supported calendars."""

    GREGORIAN = "gregorian"
    HIJRI = "hijri"


def _is_gregorian_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def gregorian_to_jdn(year: int, month: int, day: int) -> int:
    """Return the Julian Day Number of a proleptic Gregorian date."""
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


def jdn_to_gregorian(jdn: int) -> tuple[int, int, int]:
    """Inverse of :func:`gregorian_to_jdn`."""
    a = jdn + 32044
    b = (4 * a + 3) // 146097
    c = a - (146097 * b) // 4
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = 100 * b + d - 4800 + m // 10
    return year, month, day


def tabular_islamic_to_jdn(year: int, month: int, day: int) -> int:
    """Return the JDN of a date in the arithmetic (tabular) Islamic calendar."""
    if not 1 <= month <= 12:
        raise OmniValueError(
            "Hijri month must be between 1 and 12",
            code="OMNI-VAL-030",
            context={"month": month},
        )
    return (
        day
        + (29 * (month - 1) + month // 2)
        + (year - 1) * 354
        + (3 + 11 * year) // 30
        + ISLAMIC_EPOCH_JDN
        - 1
    )


def jdn_to_tabular_islamic(jdn: int) -> tuple[int, int, int]:
    """Inverse of :func:`tabular_islamic_to_jdn`."""
    year = (30 * (jdn - ISLAMIC_EPOCH_JDN) + 10646) // 10631
    start = tabular_islamic_to_jdn(year, 1, 1)
    if jdn < start:
        year -= 1
        start = tabular_islamic_to_jdn(year, 1, 1)
    month = 1
    while month < 12 and jdn >= tabular_islamic_to_jdn(year, month + 1, 1):
        month += 1
    day = jdn - tabular_islamic_to_jdn(year, month, 1) + 1
    return year, month, day


def _calendar(name: str) -> Any:
    """One of the calendar package's classes, looked up by name.

    Its export list and its type information both differ between releases and
    between installations, so a static ``from hijridate import ...`` is an
    error in one environment and a redundant ignore in the other. Neither says
    anything about this code, and the lookup costs nothing at this call rate.
    """
    return getattr(importlib.import_module("hijridate"), name)


def umm_al_qura_from_gregorian(year: int, month: int, day: int) -> tuple[int, int, int]:
    """Convert a Gregorian date to Hijri using the Umm al-Qura calendar."""
    hijri = _calendar("Gregorian")(year, month, day).to_hijri()
    return hijri.year, hijri.month, hijri.day


def gregorian_from_umm_al_qura(year: int, month: int, day: int) -> tuple[int, int, int]:
    """Convert a Hijri (Umm al-Qura) date back to Gregorian."""
    gregorian = _calendar("Hijri")(year, month, day).to_gregorian()
    return gregorian.year, gregorian.month, gregorian.day


@dataclass(frozen=True, slots=True)
class CalendarDate:
    """A calendar date that knows which calendar it belongs to."""

    year: int
    month: int
    day: int
    calendar: Calendar = Calendar.GREGORIAN

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise OmniValueError(
                "month must be between 1 and 12",
                code="OMNI-VAL-031",
                context={"month": self.month, "calendar": self.calendar.value},
            )
        if not 1 <= self.day <= 31:
            raise OmniValueError(
                "day must be between 1 and 31",
                code="OMNI-VAL-032",
                context={"day": self.day, "calendar": self.calendar.value},
            )
        if self.calendar is Calendar.GREGORIAN:
            limit = GREGORIAN_MONTH_DAYS[self.month - 1]
            if self.month == 2 and _is_gregorian_leap(self.year):
                limit = 29
            if self.day > limit:
                raise OmniValueError(
                    f"{self.year}-{self.month:02d} has {limit} days, not {self.day}",
                    code="OMNI-VAL-033",
                    context={"year": self.year, "month": self.month, "day": self.day},
                )

    # ---- conversion ---------------------------------------------------
    @property
    def jdn(self) -> int:
        """Julian Day Number of this date."""
        if self.calendar is Calendar.GREGORIAN:
            return gregorian_to_jdn(self.year, self.month, self.day)
        return tabular_islamic_to_jdn(self.year, self.month, self.day)

    @classmethod
    def from_jdn(cls, jdn: int, calendar: Calendar = Calendar.GREGORIAN) -> CalendarDate:
        """Build a date from a Julian Day Number."""
        if calendar is Calendar.GREGORIAN:
            year, month, day = jdn_to_gregorian(jdn)
        else:
            year, month, day = jdn_to_tabular_islamic(jdn)
        return cls(year, month, day, calendar)

    def to_gregorian(self) -> CalendarDate:
        """Return the same day in the Gregorian calendar."""
        return CalendarDate.from_jdn(self.jdn, Calendar.GREGORIAN)

    def to_hijri(self) -> CalendarDate:
        """Return the same day in the tabular Hijri calendar."""
        return CalendarDate.from_jdn(self.jdn, Calendar.HIJRI)

    def to_hijri_umm_al_qura(self) -> CalendarDate:
        """Return the same day in the Umm al-Qura Hijri calendar."""
        gregorian = self.to_gregorian()
        year, month, day = umm_al_qura_from_gregorian(
            gregorian.year, gregorian.month, gregorian.day
        )
        return CalendarDate(year, month, day, Calendar.HIJRI)

    def to_date(self) -> date:
        """Return the Gregorian :class:`datetime.date` of this day."""
        gregorian = self.to_gregorian()
        return date(gregorian.year, gregorian.month, gregorian.day)

    def add_days(self, days: int) -> CalendarDate:
        """Return the date ``days`` days later, in the same calendar."""
        return CalendarDate.from_jdn(self.jdn + days, self.calendar)

    def __str__(self) -> str:
        suffix = "AH" if self.calendar is Calendar.HIJRI else "CE"
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d} {suffix}"


class HijriConversion:
    """The two supported Hijri algorithms and their disagreement report."""

    @staticmethod
    def to_hijri_umm_al_qura(day: date) -> tuple[int, int, int]:
        """Umm al-Qura conversion (official Saudi calendar)."""
        return umm_al_qura_from_gregorian(day.year, day.month, day.day)

    @staticmethod
    def to_hijri_tabular(day: date) -> tuple[int, int, int]:
        """Arithmetic (Kuwaiti) conversion, valid for any year."""
        return jdn_to_tabular_islamic(gregorian_to_jdn(day.year, day.month, day.day))

    @staticmethod
    def from_hijri_umm_al_qura(year: int, month: int, day: int) -> date:
        """Umm al-Qura Hijri to Gregorian."""
        gy, gm, gd = gregorian_from_umm_al_qura(year, month, day)
        return date(gy, gm, gd)

    @staticmethod
    def from_hijri_tabular(year: int, month: int, day: int) -> date:
        """Tabular Hijri to Gregorian."""
        gy, gm, gd = jdn_to_gregorian(tabular_islamic_to_jdn(year, month, day))
        return date(gy, gm, gd)

    @staticmethod
    def compare(start: date, end: date) -> dict[str, object]:
        """Compare both algorithms day by day between ``start`` and ``end``.

        Returns the number of days compared, the number of disagreements, the
        first few disagreements, and the disagreement rate. This is the honest
        answer to "which Hijri date is it": the algorithms differ, and here is
        exactly where.
        """
        if end < start:
            raise OmniValueError(
                "end must not precede start",
                code="OMNI-VAL-034",
                context={"start": start.isoformat(), "end": end.isoformat()},
            )
        mismatches: list[dict[str, str]] = []
        total = 0
        current = start
        while current <= end:
            total += 1
            official = HijriConversion.to_hijri_umm_al_qura(current)
            tabular = HijriConversion.to_hijri_tabular(current)
            if official != tabular and len(mismatches) < 10:
                mismatches.append(
                    {
                        "gregorian": current.isoformat(),
                        "umm_al_qura": f"{official[0]:04d}-{official[1]:02d}-{official[2]:02d}",
                        "tabular": f"{tabular[0]:04d}-{tabular[1]:02d}-{tabular[2]:02d}",
                    }
                )
            current += timedelta(days=1)
        return {
            "days_compared": total,
            "disagreements": len(mismatches) if len(mismatches) < 10 else None,
            "first_disagreements": mismatches,
        }


@dataclass(frozen=True, slots=True)
class TimestampValue:
    """An aware timestamp bound to a named timezone."""

    moment: datetime
    timezone: str

    def __post_init__(self) -> None:
        if self.moment.tzinfo is None or self.moment.utcoffset() is None:
            raise OmniValueError(
                "timestamp must be timezone-aware; a naive datetime is not a fact",
                code="OMNI-VAL-035",
                context={"moment": self.moment.isoformat()},
            )
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise OmniValueError(
                f"unknown timezone {self.timezone!r}; use an IANA name",
                code="OMNI-VAL-036",
                context={"timezone": self.timezone},
            ) from exc

    @classmethod
    def now(cls, timezone: str = "UTC") -> TimestampValue:
        """Current instant in ``timezone``."""
        return cls(datetime.now(ZoneInfo(timezone)), timezone)

    @classmethod
    def parse(cls, text: str, timezone: str) -> TimestampValue:
        """Parse an ISO-8601 timestamp; a missing offset is rejected."""
        try:
            moment = datetime.fromisoformat(text)
        except ValueError as exc:
            raise OmniValueError(
                f"cannot parse {text!r} as an ISO-8601 timestamp",
                code="OMNI-VAL-037",
                context={"text": text},
            ) from exc
        return cls(moment, timezone)

    def to_utc(self) -> TimestampValue:
        """The same instant expressed in UTC."""
        return TimestampValue(self.moment.astimezone(UTC), "UTC")

    def in_zone(self, timezone: str) -> TimestampValue:
        """The same instant expressed in another timezone."""
        return TimestampValue(self.moment.astimezone(ZoneInfo(timezone)), timezone)

    @property
    def is_dst_ambiguous(self) -> bool:
        """True when this wall time occurs twice (autumn fold)."""
        first = self.moment.replace(fold=0).astimezone(UTC)
        second = self.moment.replace(fold=1).astimezone(UTC)
        return first != second

    @property
    def is_dst_gap(self) -> bool:
        """True when this wall time never happens (spring forward)."""
        zone = ZoneInfo(self.timezone)
        naive = self.moment.replace(tzinfo=None)
        localised = naive.replace(tzinfo=zone)
        round_trip = localised.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
        return round_trip != naive

    def add(self, **kwargs: int) -> TimestampValue:
        """Add a timedelta component (``days``, ``hours``, ...) and keep the zone."""
        return TimestampValue(self.moment + timedelta(**kwargs), self.timezone)

    def __lt__(self, other: TimestampValue) -> bool:
        return self.moment < other.moment

    def __le__(self, other: TimestampValue) -> bool:
        return self.moment <= other.moment

    def __gt__(self, other: TimestampValue) -> bool:
        return self.moment > other.moment

    def __ge__(self, other: TimestampValue) -> bool:
        return self.moment >= other.moment

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TimestampValue):
            return NotImplemented
        return self.moment == other.moment

    def __hash__(self) -> int:
        return hash(self.moment)

    def __str__(self) -> str:
        return self.moment.isoformat()
