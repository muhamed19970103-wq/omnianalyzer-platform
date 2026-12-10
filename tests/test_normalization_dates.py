"""Dates: the written shape, the ambiguity kept, and the Hijri date for display only."""

from __future__ import annotations

from datetime import date

import pytest

from omni.normalization.dates import hijri_display, read_date


class TestTheWrittenShapes:
    """The written shapes: digits, Arabic-Indic digits, named months, Hijri."""

    def test_an_iso_date_is_read_without_ambiguity(self) -> None:
        """YYYY-MM-DD has one reading and it is recorded as such."""
        reading = read_date("2026-01-02")
        assert reading.value == date(2026, 1, 2)
        assert "N-DT-01" in reading.trace.considered
        assert not reading.ambiguous

    def test_an_arabic_named_month_with_indic_digits(self) -> None:
        """«٢ يناير ٢٠٢٦» is the Egyptian way of writing the second of January."""
        reading = read_date("٢ يناير ٢٠٢٦")
        assert reading.value == date(2026, 1, 2)
        assert "N-DT-02" in reading.trace.considered

    def test_an_english_named_month(self) -> None:
        """A supplier's invoice writes Jan 2, 2026."""
        assert read_date("Jan 2, 2026").value == date(2026, 1, 2)

    def test_day_first_when_the_text_forces_it(self) -> None:
        """25 is not a month, so the reading is not ambiguous."""
        reading = read_date("25/01/2026")
        assert reading.value == date(2026, 1, 25)
        assert not reading.ambiguous


class TestTheAmbiguity:
    """A day-first date that could be month-first keeps both candidates and says so."""

    def test_two_readings_are_returned_and_neither_is_chosen(self) -> None:
        """02/01/2026 is two dates, and the platform does not pick one."""
        reading = read_date("02/01/2026")
        assert reading.value is None
        assert reading.ambiguous
        assert len(reading.candidates) == 2
        assert reading.code == "OMNI-NRM-014"

    def test_a_declared_policy_picks_one_reading(self) -> None:
        """The file's policy is a declaration, and it is applied."""
        assert read_date("02/01/2026", day_first=True).value == date(2026, 1, 2)
        assert read_date("02/01/2026", day_first=False).value == date(2026, 2, 1)

    def test_the_ambiguous_explanation_shows_both_readings(self) -> None:
        """The user is told both dates, not that something went wrong."""
        text = read_date("02/01/2026").explain_ar()
        assert "2026-01-02" in text
        assert "2026-02-01" in text


class TestHijri:
    """A Hijri date is read and shown with its Gregorian counterpart, never converted silently."""

    def test_the_hijri_date_is_computed_for_display(self) -> None:
        """The Umm al-Qura date comes from the values layer, not from a guess."""
        text = hijri_display(date(2026, 1, 2))
        assert "1447" in text
        assert any(month in text for month in ("رجب", "شعبان", "جمادى"))

    def test_the_hijri_date_never_replaces_the_gregorian_value(self) -> None:
        """A Hijri month depends on sighting, so it is shown and never calculated with."""
        reading = read_date("2026-01-02", with_hijri=True)
        assert reading.value == date(2026, 1, 2)
        assert reading.hijri is not None
        assert reading.value.isoformat() == "2026-01-02"

    def test_the_explanation_says_the_hijri_is_for_display(self) -> None:
        """The sentence tells the user the Hijri date did not enter the arithmetic."""
        text = read_date("2026-01-02", with_hijri=True).explain_ar()
        assert "للعرض فقط" in text


class TestRefusals:
    """A date that cannot be read comes back empty with a code and an Arabic reason."""

    def test_text_without_a_date_is_refused(self) -> None:
        """No date pattern means no date."""
        reading = read_date("بلا تاريخ")
        assert reading.value is None
        assert reading.code == "OMNI-NRM-013"

    def test_an_empty_value_is_reported_as_empty(self) -> None:
        """An empty cell is not a misread date."""
        assert read_date("").code == "OMNI-NRM-015"

    def test_the_digits_are_folded_before_the_reading(self) -> None:
        """Indic digits are a rule in the trace, not a hidden step."""
        reading = read_date("٢٠٢٦-٠١-٠٢")
        assert reading.value == date(2026, 1, 2)
        assert "N-AR-10" in reading.trace.considered


class TestNV04:
    """NV-04: a two-digit year was read as a first-century date.

    Measured on ``022c128``: ``read_date("3/12/26", day_first=True).value`` was
    ``0026-12-03``. A value came back, the trace was clean, and the date is one no
    client file means. Two-digit years are the normal shape of an export written
    out of a spreadsheet, so they get the POSIX window every other tool uses.
    """

    @pytest.mark.parametrize(
        ("written", "day_first", "expected"),
        [
            ("3/12/26", True, "2026-12-03"),
            ("3/12/26", False, "2026-03-12"),
            ("03/12/68", True, "2068-12-03"),
            ("03/12/69", True, "1969-12-03"),
        ],
    )
    def test_nv04_a_two_digit_year_is_windowed_not_read_as_year_26(
        self, written: str, day_first: bool, expected: str
    ) -> None:
        """NV-04: 00-68 is this century, 69-99 is the last one."""
        assert read_date(written, day_first=day_first).value.isoformat() == expected

    def test_nv04_a_four_digit_year_is_untouched(self) -> None:
        """NV-04: the window must not move a year that was already written in full."""
        assert read_date("03/12/1999", day_first=True).value.isoformat() == "1999-12-03"


class TestNV05:
    """NV-05: the ambiguous-date refusal named neither date and offered no way out.

    Measured on ``022c128``: ``read_date("03/12/2026").reason_ar`` was one generic
    sentence. The user holding that file is left to work out which two days are
    meant and what to change, the same gap the number caveat had.
    """

    def test_nv05_the_refusal_carries_both_dates(self) -> None:
        """NV-05: both readings are written out in the sentence."""
        reading = read_date("03/12/2026")
        assert reading.code == "OMNI-NRM-014"
        assert "2026-12-03" in reading.reason_ar
        assert "2026-03-12" in reading.reason_ar

    @pytest.mark.parametrize(
        ("day_first", "expected"), [(True, "2026-12-03"), (False, "2026-03-12")]
    )
    def test_nv05_a_declared_policy_settles_it(self, day_first: bool, expected: str) -> None:
        """NV-05: the project's own day/month order reads the date decisively."""
        assert read_date("03/12/2026", day_first=day_first).value.isoformat() == expected
