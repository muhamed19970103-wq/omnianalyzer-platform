"""Budget versus actual: sign, direction and the flexed budget."""

from __future__ import annotations

from decimal import Decimal
from typing import ClassVar

import pytest

from omni.business.budget import BudgetError, flex, report, variance


class TestVariance:
    """The sign is always actual minus budget; the direction decides good or bad."""

    def test_revenue_above_budget_is_favourable(self) -> None:
        """More revenue than planned is good."""
        result = variance("sales", "1000", "1100", direction="revenue")
        assert result.variance == Decimal("100.00")
        assert result.favourable is True

    def test_cost_above_budget_is_adverse(self) -> None:
        """More cost than planned is bad even though the number is positive."""
        result = variance("rent", "500", "520", direction="cost")
        assert result.variance == Decimal("20.00")
        assert result.favourable is False

    def test_cost_below_budget_is_favourable(self) -> None:
        """A negative cost variance is good."""
        result = variance("rent", "500", "480", direction="cost")
        assert result.variance == Decimal("-20.00")
        assert result.favourable is True

    def test_revenue_below_budget_is_adverse(self) -> None:
        """A negative revenue variance is bad."""
        result = variance("sales", "1000", "900", direction="revenue")
        assert result.favourable is False

    def test_percentage_is_none_on_a_zero_budget(self) -> None:
        """A percentage of zero has no meaning, so it is None."""
        result = variance("new line", "0", "50")
        assert result.variance_pct is None

    def test_percentage_is_relative_to_the_budget(self) -> None:
        """20 on 500 is 4 percent."""
        result = variance("rent", "500", "520")
        assert result.variance_pct == Decimal("4.00")

    def test_bad_direction_is_refused(self) -> None:
        """A direction that is neither revenue nor cost is refused."""
        with pytest.raises(BudgetError, match="direction must be"):
            variance("rent", "1", "2", direction="profit")


class TestFlex:
    """A variable line is compared with the cost its volume justifies."""

    def test_variable_line_scales_with_volume(self) -> None:
        """Half the volume should cost half the planned material."""
        result = flex(
            "material",
            "1000",
            "600",
            budget_volume="100",
            actual_volume="50",
            variable=True,
        )
        assert result.budget == Decimal("500.00")
        assert result.variance == Decimal("100.00")

    def test_fixed_line_keeps_the_planned_cost(self) -> None:
        """A fixed line does not move with volume."""
        result = flex(
            "rent",
            "1000",
            "1000",
            budget_volume="100",
            actual_volume="50",
            variable=False,
        )
        assert result.budget == Decimal("1000.00")
        assert result.favourable is True

    def test_zero_budget_volume_is_refused(self) -> None:
        """The volume ratio is undefined without a planned volume."""
        with pytest.raises(BudgetError, match="budget_volume is zero"):
            flex("material", "1000", "600", budget_volume="0", actual_volume="50")


class TestReport:
    """Totals add lines of one direction and name the worst adverse line."""

    ROWS: ClassVar[list[dict[str, str]]] = [
        {"line": "material", "budget": "1000", "actual": "1100"},
        {"line": "rent", "budget": "500", "actual": "480"},
        {"line": "wages", "budget": "2000", "actual": "2100"},
    ]

    def test_totals_and_adverse_count(self) -> None:
        """Budget 3500, actual 3680, two adverse lines."""
        result = report(self.ROWS)
        assert result.budget_total == Decimal("3500.00")
        assert result.actual_total == Decimal("3680.00")
        assert result.variance_total == Decimal("180.00")
        assert result.adverse_count == 2

    def test_worst_line_is_the_largest_adverse_variance(self) -> None:
        """Material is 100 over, wages 100 over, so the first by that magnitude."""
        result = report(self.ROWS)
        assert result.worst_line in {"material", "wages"}

    def test_a_clean_report_has_no_worst_line(self) -> None:
        """Nothing adverse means no line to name."""
        result = report([{"line": "rent", "budget": "500", "actual": "400"}])
        assert result.worst_line == ""
        assert result.adverse_count == 0

    def test_mixed_directions_are_refused(self) -> None:
        """Revenue plus cost totals a number that means nothing."""
        rows = [
            {"line": "sales", "budget": "1000", "actual": "1100", "direction": "revenue"},
            {"line": "rent", "budget": "500", "actual": "480", "direction": "cost"},
        ]
        with pytest.raises(BudgetError, match="cannot mix directions"):
            report(rows)

    def test_empty_report_is_refused(self) -> None:
        """A report with no lines is not a report."""
        with pytest.raises(BudgetError, match="at least one line"):
            report([])

    def test_row_without_a_line_is_refused(self) -> None:
        """The line name is what a reader reads first."""
        with pytest.raises(BudgetError, match="missing 'line'"):
            report([{"budget": "1", "actual": "2"}])

    def test_to_dict_is_json_safe(self) -> None:
        """Every number leaves as a string."""
        payload = report(self.ROWS).to_dict()
        assert payload["budget_total"] == "3500.00"
        assert payload["lines"][0]["line"] == "material"
