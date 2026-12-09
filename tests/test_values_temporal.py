"""Calendars, Hijri conversion and timezone handling."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from omni.core.exceptions import OmniValueError
from omni.values.temporal import (
    Calendar,
    CalendarDate,
    HijriConversion,
    TimestampValue,
    gregorian_to_jdn,
    jdn_to_gregorian,
)


def test_jdn_round_trip_for_a_century_of_dates() -> None:
    for year in range(1900, 2100, 7):
        for month in (1, 2, 3, 6, 9, 12):
            jdn = gregorian_to_jdn(year, month, 15)
            assert jdn_to_gregorian(jdn) == (year, month, 15)


def test_gregorian_hijri_round_trip() -> None:
    for day in (date(2026, 1, 1), date(2026, 12, 8), date(2000, 2, 29), date(1990, 7, 4)):
        hijri = CalendarDate(day.year, day.month, day.day).to_hijri()
        assert hijri.calendar is Calendar.HIJRI
        assert hijri.to_gregorian().to_date() == day


def test_known_conversion_matches_umm_al_qura() -> None:
    official = HijriConversion.to_hijri_umm_al_qura(date(2026, 12, 8))
    assert official == (1448, 6, 28)
    assert HijriConversion.from_hijri_umm_al_qura(*official) == date(2026, 12, 8)


def test_month_boundaries_are_consistent() -> None:
    for hijri_month in range(1, 13):
        first = CalendarDate(1447, hijri_month, 1, Calendar.HIJRI)
        gregorian = first.to_gregorian()
        assert gregorian.to_hijri() == first
        last = CalendarDate(1447, hijri_month, 29, Calendar.HIJRI)
        assert last.to_gregorian().to_hijri() == last


def test_leap_day_is_accepted_only_in_leap_years() -> None:
    CalendarDate(2024, 2, 29)
    with pytest.raises(OmniValueError, match="has 28 days"):
        CalendarDate(2023, 2, 29)


def test_invalid_month_and_day_are_rejected() -> None:
    with pytest.raises(OmniValueError):
        CalendarDate(2026, 13, 1)
    with pytest.raises(OmniValueError):
        CalendarDate(2026, 1, 32)


def test_compare_reports_the_disagreement_between_algorithms() -> None:
    report = HijriConversion.compare(date(2025, 1, 1), date(2025, 12, 31))
    assert report["days_compared"] == 365
    assert isinstance(report["first_disagreements"], list)


def test_naive_timestamp_is_rejected() -> None:

    with pytest.raises(OmniValueError, match="timezone-aware"):
        TimestampValue(datetime(2026, 12, 8, 10, 0), "Africa/Cairo")  # noqa: DTZ001


def test_timestamp_conversion_between_zones() -> None:
    value = TimestampValue.parse("2026-12-08T10:00:00+02:00", "Africa/Cairo")
    utc = value.to_utc()
    assert utc.moment.hour == 8
    assert utc.in_zone("Africa/Cairo").moment == value.moment


def test_dst_gap_is_detected() -> None:
    gap = TimestampValue.parse("2026-03-29T01:30:00+00:00", "Europe/London")
    assert gap.is_dst_gap is True


def test_unknown_timezone_is_rejected() -> None:
    with pytest.raises(OmniValueError, match="unknown timezone"):
        TimestampValue(datetime(2026, 1, 1, tzinfo=UTC), "Mars/Olympus")
