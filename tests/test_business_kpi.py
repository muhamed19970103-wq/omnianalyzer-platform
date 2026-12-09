"""KPI library: the ratio, its inputs, and its refusals."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.business.kpi import KPI_LIBRARY, KpiError, compute, compute_all, get

BASE = {
    "revenue": "1000",
    "cogs": "600",
    "net_profit": "120",
    "current_assets": "500",
    "current_liabilities": "250",
    "inventory": "100",
    "total_assets": "2000",
    "equity": "800",
    "total_liabilities": "1200",
    "average_inventory": "150",
    "receivables": "200",
    "payables": "90",
    "operating_expenses": "200",
    "ebit": "180",
    "interest_expense": "60",
}


class TestCompute:
    """Each KPI divides the inputs its formula names."""

    def test_gross_margin(self) -> None:
        """(1000 - 600) / 1000 is 0.4."""
        assert compute("gross_margin", BASE) == Decimal("0.4000")

    def test_net_margin_is_signed(self) -> None:
        """A loss gives a negative margin, not an absolute one."""
        values = {**BASE, "net_profit": "-50"}
        assert compute("net_margin", values) == Decimal("-0.0500")

    def test_current_ratio(self) -> None:
        """500 / 250 is 2."""
        assert compute("current_ratio", BASE) == Decimal("2.0000")

    def test_quick_ratio_removes_inventory(self) -> None:
        """(500 - 100) / 250 is 1.6."""
        assert compute("quick_ratio", BASE) == Decimal("1.6000")

    def test_days_sales_outstanding_uses_365(self) -> None:
        """200 / 1000 * 365 is 73 days."""
        assert compute("days_sales_outstanding", BASE) == Decimal("73.0000")

    def test_interest_cover(self) -> None:
        """180 / 60 is 3."""
        assert compute("interest_cover", BASE) == Decimal("3.0000")

    def test_places_rounds_half_up(self) -> None:
        """Two places, half up, on a repeating division."""
        values = {**BASE, "revenue": "3", "cogs": "1"}
        assert compute("gross_margin", values, places=2) == Decimal("0.67")

    def test_places_none_keeps_the_division(self) -> None:
        """A caller that wants the raw quotient gets it."""
        values = {**BASE, "revenue": "3", "cogs": "1"}
        raw = compute("gross_margin", values, places=None)
        assert raw == Decimal(2) / Decimal(3)


class TestRefusals:
    """A KPI is refused rather than computed from a missing or zero input."""

    def test_zero_base_is_refused_by_name(self) -> None:
        """A zero revenue cannot carry a margin."""
        with pytest.raises(KpiError, match="gross_margin: the base"):
            compute("gross_margin", {**BASE, "revenue": "0"})

    def test_missing_input_is_named(self) -> None:
        """The message says which input is missing."""
        with pytest.raises(KpiError, match=r"needs \['cogs'\]"):
            compute("gross_margin", {"revenue": "10"})

    def test_float_is_refused(self) -> None:
        """A float input is not exact, so it is refused."""
        with pytest.raises(KpiError, match="float"):
            compute("gross_margin", {"revenue": 10.5, "cogs": "1"})

    def test_unknown_kpi_is_refused(self) -> None:
        """An unknown name lists the known ones."""
        with pytest.raises(KpiError, match="unknown KPI"):
            compute("ebitda_margin", BASE)
        with pytest.raises(KpiError):
            get("nope")

    def test_non_numeric_input_is_refused(self) -> None:
        """Text that is not a number is refused with the value shown."""
        with pytest.raises(KpiError, match="not a number"):
            compute("gross_margin", {"revenue": "abc", "cogs": "1"})


class TestLibrary:
    """The shipped library is complete and self-describing."""

    def test_every_kpi_has_a_formula_and_inputs(self) -> None:
        """A KPI without a written formula cannot be audited."""
        for kpi in KPI_LIBRARY:
            assert kpi.formula
            assert len(kpi.requires) >= 2
            assert kpi.unit in {"ratio", "times", "days"}

    def test_names_are_unique(self) -> None:
        """Two KPIs with one name would overwrite each other in a report."""
        names = [kpi.name for kpi in KPI_LIBRARY]
        assert len(names) == len(set(names))

    def test_compute_all_marks_unavailable_kpis_as_none(self) -> None:
        """Only the KPIs whose inputs are present come back as numbers."""
        out = compute_all({"revenue": "100", "cogs": "40"})
        assert out["gross_margin"] == Decimal("0.6000")
        assert out["net_margin"] is None
        assert out["current_ratio"] is None

    def test_compute_all_marks_a_zero_base_as_none(self) -> None:
        """A refused KPI does not stop the others."""
        out = compute_all({"revenue": "0", "cogs": "0"})
        assert out["gross_margin"] is None
