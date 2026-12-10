"""Dates: the written shape, the ambiguity kept, and the Hijri date for display only."""

from __future__ import annotations

from datetime import date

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
        reading = read_date("٢٠٢٦-٠١-٠٢")  # noqa: RUF001 - the Arabic characters are the input under test
        assert reading.value == date(2026, 1, 2)
        assert "N-AR-10" in reading.trace.considered
