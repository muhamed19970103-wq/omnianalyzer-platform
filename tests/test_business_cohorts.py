"""Cohorts: first-period grouping, returns per period, averages across cohorts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import ClassVar

import pytest

from omni.business.cohorts import CohortError, build, period_key


def _event(customer: str, year: int, month: int, day: int = 1) -> dict[str, object]:
    return {"customer": customer, "ts": datetime(year, month, day)}  # noqa: DTZ001 - a naive timestamp is the value under test


class TestPeriodKey:
    """A period label is stable for a date inside it."""

    def test_month(self) -> None:
        """January 2026 is 2026-01."""
        assert period_key(datetime(2026, 1, 31), "month") == "2026-01"  # noqa: DTZ001 - a naive timestamp is the value under test

    def test_quarter(self) -> None:
        """February is in the first quarter."""
        assert period_key(datetime(2026, 2, 1), "quarter") == "2026-Q1"  # noqa: DTZ001 - a naive timestamp is the value under test

    def test_year(self) -> None:
        """Any month gives the year."""
        assert period_key(datetime(2026, 12, 1), "year") == "2026"  # noqa: DTZ001 - a naive timestamp is the value under test

    def test_bad_period_is_refused(self) -> None:
        """A week is not a supported period here."""
        with pytest.raises(CohortError, match="period must be"):
            period_key(datetime(2026, 1, 1), "week")  # noqa: DTZ001 - a naive timestamp is the value under test


class TestBuild:
    """The matrix counts each cohort against its own size."""

    EVENTS: ClassVar[list[dict[str, object]]] = [
        _event("a", 2026, 1, 5),
        _event("b", 2026, 1, 9),
        _event("a", 2026, 2, 2),
        _event("b", 2026, 3, 1),
        _event("a", 2026, 3, 3),
    ]

    def test_single_cohort_sizes_and_rates(self) -> None:
        """Two customers start in January; period 1 keeps one of them."""
        matrix = build(self.EVENTS, periods=3)
        assert len(matrix.rows) == 1
        row = matrix.rows[0]
        assert row.cohort == "2026-01"
        assert row.size == 2
        assert row.active == (2, 1, 2)
        assert row.rates[1] == Decimal("0.5000")

    def test_customers_are_grouped_by_their_first_event(self) -> None:
        """A customer who returns later stays in the first cohort."""
        events = [*self.EVENTS, _event("c", 2026, 2, 4)]
        matrix = build(events, periods=2)
        assert [row.cohort for row in matrix.rows] == ["2026-01", "2026-02"]
        assert matrix.rows[1].size == 1

    def test_a_period_that_has_not_happened_is_none(self) -> None:
        """A zero would read as total churn, so the future is None."""
        matrix = build([_event("a", 2026, 1, 1)], periods=3)
        assert matrix.rows[0].rates == (Decimal("1.0000"), None, None)

    def test_average_skips_periods_that_have_not_happened(self) -> None:
        """The average is over the cohorts that have a rate for that index."""
        matrix = build(self.EVENTS, periods=3)
        assert matrix.average[0] == Decimal("1.0000")
        assert matrix.average[1] == Decimal("0.5000")

    def test_quarter_cohorts_label_their_quarter(self) -> None:
        """Two months in one quarter make one cohort."""
        matrix = build(
            [_event("a", 2026, 1, 1), _event("b", 2026, 2, 1)], period="quarter", periods=2
        )
        assert matrix.rows[0].cohort == "2026-Q1"
        assert matrix.rows[0].size == 2

    def test_to_dict_is_json_safe(self) -> None:
        """Rates leave as strings and missing rates as null."""
        payload = build(self.EVENTS, periods=2).to_dict()
        assert payload["rows"][0]["rates"] == ["1.0000", "0.5000"]


class TestRefusals:
    """Bad inputs are named, not guessed."""

    def test_empty_events_are_refused(self) -> None:
        """No events means no cohorts."""
        with pytest.raises(CohortError, match="no events"):
            build([])

    def test_periods_below_one_is_refused(self) -> None:
        """A matrix needs at least one period."""
        with pytest.raises(CohortError, match="at least 1"):
            build([_event("a", 2026, 1, 1)], periods=0)

    def test_missing_customer_is_refused(self) -> None:
        """A row without a customer cannot join a cohort."""
        with pytest.raises(CohortError, match="missing 'customer'"):
            build([{"ts": datetime(2026, 1, 1)}])  # noqa: DTZ001 - a naive timestamp is the value under test

    def test_timestamp_must_be_a_datetime(self) -> None:
        """A string date is refused rather than parsed silently."""
        with pytest.raises(CohortError, match="not a datetime"):
            build([{"customer": "a", "ts": "2026-01-01"}])
