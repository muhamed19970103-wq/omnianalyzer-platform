"""Tests for column and dataset profiling."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from omni.analysis.profile import profile_column, profile_frame


def invoices() -> pl.DataFrame:
    """A small invoice frame with a null, a duplicate row and money as Decimal."""
    return pl.DataFrame(
        {
            "invoice_no": ["A-1", "A-2", "A-3", "A-1"],
            "amount": pl.Series(["100.10", "200.20", None, "100.10"], dtype=pl.Decimal(18, 2)),
            "issued_on": [date(2026, 1, 2), date(2026, 1, 5), None, date(2026, 1, 2)],
            "currency": ["EGP", "EGP", "USD", "EGP"],
            "paid": [True, False, None, True],
        }
    )


class TestColumnProfile:
    """Each column kind reports the numbers it can honestly report."""

    def test_nulls_and_distinct_are_counted(self) -> None:
        """Nulls and distinct values are counted over the whole column."""
        profile = profile_column(invoices(), "invoice_no")
        assert (profile.rows, profile.nulls, profile.distinct) == (4, 0, 3)
        assert profile.kind == "text"

    def test_money_totals_are_exact_decimals(self) -> None:
        """Money is summed as Decimal, not through a binary float."""
        profile = profile_column(invoices(), "amount")
        assert profile.kind == "money"
        assert profile.total == "400.40"
        assert profile.mean == "133.4666666666666666666666667"
        assert profile.median == "100.10"
        assert profile.minimum == "100.10"
        assert profile.maximum == "200.20"

    def test_a_numeric_column_reports_sum_and_median(self) -> None:
        """Numeric columns report sum, mean and median."""
        frame = pl.DataFrame({"qty": [1, 2, 3, 4]})
        profile = profile_column(frame, "qty")
        assert profile.kind == "numeric"
        assert profile.total == "10"
        assert profile.mean == "2.5"
        assert profile.median == "2.5"

    def test_a_text_column_reports_its_top_values(self) -> None:
        """Top values are counted and ordered by count."""
        profile = profile_column(invoices(), "currency")
        assert profile.top_values[0] == ("EGP", 3)
        assert profile.top_values[1] == ("USD", 1)

    def test_a_date_column_reports_its_range(self) -> None:
        """Date columns report the earliest and latest date."""
        profile = profile_column(invoices(), "issued_on")
        assert profile.kind == "date"
        assert profile.minimum == "2026-01-02"
        assert profile.maximum == "2026-01-05"
        assert profile.nulls == 1

    def test_a_boolean_column_is_counted(self) -> None:
        """Booleans are counted as values, not coerced to numbers."""
        profile = profile_column(invoices(), "paid")
        assert profile.kind == "boolean"
        assert profile.nulls == 1
        assert profile.top_values[0] == ("True", 2)

    def test_an_empty_column_is_profiled_without_a_range(self) -> None:
        """A column with no values reports no range instead of crashing."""
        frame = pl.DataFrame({"amount": pl.Series([], dtype=pl.Decimal(18, 2))})
        profile = profile_column(frame, "amount")
        assert (profile.rows, profile.nulls, profile.total) == (0, 0, None)


class TestDatasetProfile:
    """The dataset view counts rows, columns and exact duplicate rows."""

    def test_duplicate_rows_are_counted(self) -> None:
        """Exact duplicate rows are counted, not just duplicate keys."""
        profile = profile_frame(invoices())
        assert (profile.rows, profile.columns) == (4, 5)
        assert profile.duplicate_rows == 1

    def test_a_column_is_reachable_by_name(self) -> None:
        """A caller can ask for one column without scanning the tuple."""
        profile = profile_frame(invoices())
        assert profile.column("currency").distinct == 2

    def test_an_unknown_column_is_a_key_error(self) -> None:
        """Asking for a column that does not exist is a named error."""
        with pytest.raises(KeyError):
            profile_frame(invoices()).column("missing")

    def test_the_report_is_json_ready(self) -> None:
        """Every value in the dict form is a JSON type."""
        payload = profile_frame(invoices()).to_dict()
        assert payload["rows"] == 4
        assert isinstance(payload["profiles"][0]["null_share"], float)
        assert payload["profiles"][1]["total"] == "400.40"
