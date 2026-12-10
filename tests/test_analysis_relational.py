"""Join, group, pivot, window and money sums against pandas answers."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import polars as pl
import pytest

from omni.analysis.relational import (
    DuplicateKeyError,
    collect,
    group,
    join,
    money_sum,
    pivot,
    scan,
    window,
)

INVOICES = pl.DataFrame(
    {
        "invoice_no": ["A", "B", "C", "D", "E"],
        "customer": ["عميل 1", "عميل 1", "عميل 2", "عميل 2", "عميل 3"],
        "currency": ["EGP", "EGP", "EGP", "USD", "USD"],
        "amount": [100.0, 50.0, 200.0, 75.0, 25.0],
        "issued_on": ["2026-01-05", "2026-01-01", "2026-02-10", "2026-02-02", "2026-03-01"],
    }
)


class TestGroup:
    """Grouped aggregates match the pandas answer."""

    def test_sum_and_count_match_pandas(self) -> None:
        """The total and the row count agree with pandas groupby."""
        result = group(INVOICES, by="currency", aggregations={"amount": ["sum", "count"]})
        expected = (
            pd.DataFrame(INVOICES.to_pandas()).groupby("currency")["amount"].agg(["sum", "count"])
        )
        assert result["currency"].to_list() == expected.index.to_list()
        assert result["amount_sum"].to_list() == pytest.approx(expected["sum"].to_list())
        assert result["amount_count"].to_list() == expected["count"].to_list()
        assert result["rows"].to_list() == expected["count"].to_list()

    def test_two_keys_are_grouped_in_order(self) -> None:
        """Two keys give one row per pair, sorted by the keys."""
        result = group(INVOICES, by=["currency", "customer"], aggregations={"amount": ["max"]})
        expected = (
            pd.DataFrame(INVOICES.to_pandas())
            .groupby(["currency", "customer"])["amount"]
            .max()
            .reset_index()
        )
        assert result.height == expected.shape[0]
        assert result["amount_max"].to_list() == pytest.approx(expected["amount"].to_list())

    def test_an_unknown_aggregation_is_refused(self) -> None:
        """A misspelled operation is a named error."""
        with pytest.raises(ValueError, match="unknown aggregation"):
            group(INVOICES, by="currency", aggregations={"amount": ["total"]})  # type: ignore[list-item]

    def test_a_lazy_frame_is_accepted(self) -> None:
        """The same call works on a lazy plan."""
        result = group(INVOICES.lazy(), by="currency", aggregations={"amount": ["sum"]})
        assert result.height == 2


class TestPivot:
    """Long rows become wide columns."""

    def test_pivot_matches_pandas(self) -> None:
        """Each currency becomes a column of summed amounts."""
        result = pivot(INVOICES, index="customer", columns="currency", values="amount")
        expected = pd.DataFrame(INVOICES.to_pandas()).pivot_table(
            index="customer", columns="currency", values="amount", aggfunc="sum"
        )
        assert result.height == expected.shape[0]
        egp = result.sort("customer")["EGP"].to_list()
        assert egp == pytest.approx([150.0, 200.0, None][: len(egp)], nan_ok=True)

    def test_pivot_keeps_a_missing_combination_empty(self) -> None:
        """A customer with no USD invoice has no USD value, not a zero."""
        result = pivot(INVOICES, index="customer", columns="currency", values="amount")
        row = result.filter(pl.col("customer") == "عميل 1")
        assert row["USD"].to_list() == [None]


class TestWindow:
    """Windowed columns match pandas transform answers."""

    def test_share_sums_to_one_per_partition(self) -> None:
        """Shares inside each currency add to one."""
        result = window(INVOICES, column="amount", partition_by="currency", operation="share")
        totals = result.group_by("currency").agg(pl.col("amount_share").sum())
        assert totals["amount_share"].to_list() == pytest.approx([1.0, 1.0])

    def test_running_sum_matches_pandas_cumsum(self) -> None:
        """A running total per partition equals pandas cumsum."""
        result = window(
            INVOICES,
            column="amount",
            partition_by="currency",
            operation="running_sum",
            order_by="issued_on",
        )
        frame = pd.DataFrame(INVOICES.to_pandas()).sort_values("issued_on")
        expected = frame.groupby("currency")["amount"].cumsum().tolist()
        assert result["amount_running_sum"].to_list() == pytest.approx(expected)

    def test_rank_and_shift_need_an_order(self) -> None:
        """Ranking or shifting without an order is refused, not guessed."""
        with pytest.raises(ValueError, match="needs order_by"):
            window(INVOICES, column="amount", operation="rank")

    def test_lag_is_the_previous_row_in_the_partition(self) -> None:
        """The first row of each partition has no previous value."""
        result = window(
            INVOICES,
            column="amount",
            partition_by="currency",
            operation="lag",
            order_by="issued_on",
        ).sort("issued_on")
        # Ordered by issue date: B(EGP 50), A(EGP 100), D(USD 75), C(EGP 200), E(USD 25).
        # Each partition's first row has no previous value; A follows B and C follows A.
        assert result["amount_lag"].to_list() == [None, 50.0, None, 100.0, 75.0]

    def test_row_number_counts_inside_the_partition(self) -> None:
        """Row numbers restart at one for each partition."""
        result = window(
            INVOICES,
            column="amount",
            partition_by="currency",
            operation="row_number",
            order_by="issued_on",
        )
        assert sorted(result["amount_row_number"].to_list()) == [1, 1, 2, 2, 3]


class TestJoin:
    """Joins keep every left row that has a match, and refuse broken promises."""

    def test_a_left_join_matches_pandas(self) -> None:
        """The joined row count and the matched values agree with pandas."""
        rates = pl.DataFrame({"currency": ["EGP", "USD"], "rate": [1.0, 48.5]})
        result = join(INVOICES, rates, on="currency", how="left")
        expected = pd.DataFrame(INVOICES.to_pandas()).merge(
            rates.to_pandas(), on="currency", how="left"
        )
        assert result.height == expected.shape[0]
        assert result.sort("invoice_no")["rate"].to_list() == pytest.approx(
            expected.sort_values("invoice_no")["rate"].to_list()
        )

    def test_an_inner_join_drops_unmatched_rows(self) -> None:
        """A currency with no rate disappears on an inner join."""
        rates = pl.DataFrame({"currency": ["EGP"], "rate": [1.0]})
        result = join(INVOICES, rates, on="currency", how="inner")
        assert result.height == 3

    def test_a_promised_unique_key_is_checked(self) -> None:
        """A duplicated right key raises instead of multiplying rows."""
        rates = pl.DataFrame({"currency": ["EGP", "EGP"], "rate": [1.0, 2.0]})
        with pytest.raises(DuplicateKeyError, match="duplicated"):
            join(INVOICES, rates, on="currency", how="left", validate="many_to_one")

    def test_a_unique_key_passes_validation(self) -> None:
        """A genuinely unique key joins without complaint."""
        rates = pl.DataFrame({"currency": ["EGP", "USD"], "rate": [1.0, 48.5]})
        result = join(INVOICES, rates, on="currency", how="left", validate="many_to_one")
        assert result.height == 5


class TestMoneySum:
    """Money totals are exact decimals, not binary floats."""

    def test_the_total_is_the_decimal_total(self) -> None:
        """0.1 + 0.2 is 0.3 exactly, where a float sum gives 0.30000000000000004."""
        frame = pl.DataFrame({"amount": ["0.1", "0.2"]}).with_columns(
            pl.col("amount").cast(pl.Decimal(12, 2))
        )
        assert money_sum(frame, column="amount") == Decimal("0.30")
        assert sum([0.1, 0.2]) != 0.3

    def test_grouped_totals_are_decimals(self) -> None:
        """Each group gets its own exact total."""
        frame = pl.DataFrame(
            {"currency": ["EGP", "EGP", "USD"], "amount": ["10.10", "20.20", "5.05"]}
        ).with_columns(pl.col("amount").cast(pl.Decimal(12, 2)))
        totals = money_sum(frame, column="amount", by="currency")
        assert totals == {"EGP": Decimal("30.30"), "USD": Decimal("5.05")}


class TestScan:
    """A file on disk is opened lazily and read only when collected."""

    def test_a_parquet_round_trip(self, tmp_path) -> None:
        """Writing the frame and scanning it back gives the same rows."""
        path = tmp_path / "invoices.parquet"
        INVOICES.write_parquet(path)
        result = collect(scan(path))
        assert result.height == INVOICES.height

    def test_a_directory_of_parts_is_read_as_one_table(self, tmp_path) -> None:
        """A directory of parts is one logical table."""
        INVOICES.head(2).write_parquet(tmp_path / "part-0.parquet")
        INVOICES.tail(3).write_parquet(tmp_path / "part-1.parquet")
        result = collect(scan(tmp_path))
        assert result.height == INVOICES.height


class TestJoinValidation:
    """A promise the join does not check is worse than no promise.

    ``validate="one_to_many"`` was accepted and then ignored: the left side was
    never read, so a caller that promised its keys were unique got a silently
    multiplied result. Every value of the argument is enforced now, on the side it
    names, and an unknown value is refused instead of ignored.
    """

    def test_one_to_many_refuses_a_duplicated_left_key(self) -> None:
        """The left side holds the promise in a one-to-many join."""
        left = pl.DataFrame({"currency": ["EGP", "EGP", "USD"], "amount": [1.0, 2.0, 3.0]})
        right = pl.DataFrame({"currency": ["EGP", "USD"], "rate": [1.0, 0.03]})
        with pytest.raises(DuplicateKeyError, match="left side"):
            join(left, right, on="currency", how="left", validate="one_to_many")

    def test_one_to_many_accepts_unique_left_keys(self) -> None:
        """A unique left side passes and the join still runs."""
        left = pl.DataFrame({"currency": ["EGP", "USD"], "amount": [1.0, 2.0]})
        right = pl.DataFrame({"currency": ["EGP", "USD", "USD"], "rate": [1.0, 0.03, 0.031]})
        result = join(left, right, on="currency", how="left", validate="one_to_many")
        assert result.height == 3

    def test_an_unknown_validation_is_refused(self) -> None:
        """A typo in the promise must not quietly disable it."""
        frame = pl.DataFrame({"k": [1], "v": [1.0]})
        with pytest.raises(ValueError, match="unknown join validation"):
            join(frame, frame, on="k", validate="one2one")
