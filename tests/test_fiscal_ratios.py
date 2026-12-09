"""Known-answer tests for ratios and the two analyses."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.ratios import RatioError, compute_ratios, horizontal_analysis, vertical_analysis


def _figures() -> dict[str, str]:
    return {
        "revenue": "1000000.00",
        "cost_of_sales": "600000.00",
        "gross_profit": "400000.00",
        "net_profit": "100000.00",
        "current_assets": "400000.00",
        "inventory": "100000.00",
        "current_liabilities": "200000.00",
        "total_debt": "300000.00",
        "total_equity": "500000.00",
        "receivables": "120000.00",
        "payables": "90000.00",
    }


class TestRatios:
    """Each ratio has an answer that can be checked on paper."""

    def test_current_ratio(self) -> None:
        """400,000 ÷ 200,000 is 2.0."""
        assert compute_ratios(_figures())["current_ratio"].value == Decimal("2.0000")

    def test_quick_ratio(self) -> None:
        """(400,000 - 100,000) ÷ 200,000 is 1.5."""
        assert compute_ratios(_figures())["quick_ratio"].value == Decimal("1.5000")

    def test_gross_and_net_margin(self) -> None:
        """Gross margin is 40% and net margin is 10%."""
        ratios = compute_ratios(_figures())
        assert ratios["gross_margin"].value == Decimal("0.4000")
        assert ratios["net_margin"].value == Decimal("0.1000")

    def test_debt_to_equity(self) -> None:
        """300,000 ÷ 500,000 is 0.6."""
        assert compute_ratios(_figures())["debt_to_equity"].value == Decimal("0.6000")

    def test_days(self) -> None:
        """DSO is 43.80 days, DPO 54.75 days and DIO 60.83 days."""
        ratios = compute_ratios(_figures())
        assert ratios["dso_days"].value == Decimal("43.80")
        assert ratios["dpo_days"].value == Decimal("54.75")
        assert ratios["dio_days"].value == Decimal("60.83")

    def test_formula_and_inputs_are_reported(self) -> None:
        """A ratio carries the formula it used and the figures it divided."""
        payload = compute_ratios(_figures())["current_ratio"].to_dict()
        assert payload["formula"] == "الأصول المتداولة ÷ الالتزامات المتداولة"
        assert payload["inputs"] == {
            "current_assets": "400000.00",
            "current_liabilities": "200000.00",
        }

    def test_missing_figure_leaves_ratio_out(self) -> None:
        """A missing figure removes its ratios instead of filling a zero."""
        figures = _figures()
        del figures["inventory"]
        ratios = compute_ratios(figures)
        assert "quick_ratio" not in ratios
        assert "current_ratio" in ratios

    def test_zero_denominator_is_refused(self) -> None:
        """Zero current liabilities is a refusal with the reason, not infinity."""
        figures = _figures()
        figures["current_liabilities"] = "0"
        with pytest.raises(RatioError, match="zero denominator"):
            compute_ratios(figures)


class TestAnalyses:
    """Vertical and horizontal analysis keep their arithmetic visible."""

    def test_vertical(self) -> None:
        """Cost of sales is 60% of revenue and gross profit 40%."""
        report = vertical_analysis(_figures())
        assert report["shares_percent"]["cost_of_sales"] == "60.00"
        assert report["shares_percent"]["gross_profit"] == "40.00"

    def test_vertical_zero_base_is_refused(self) -> None:
        """A zero base cannot express shares."""
        with pytest.raises(RatioError, match="base"):
            vertical_analysis({"revenue": "0", "cost_of_sales": "10"})

    def test_horizontal(self) -> None:
        """Revenue up from 800,000 to 1,000,000 is +200,000 and +25.00%."""
        report = horizontal_analysis({"revenue": "1000000.00"}, {"revenue": "800000.00"})
        row = report["rows"]["revenue"]
        assert row["change"] == "200000.00"
        assert row["change_percent"] == "25.00"

    def test_horizontal_zero_base_says_why(self) -> None:
        """A zero prior figure has no percentage, and the row says so."""
        report = horizontal_analysis({"revenue": "1000"}, {"revenue": "0"})
        assert report["rows"]["revenue"]["change_percent"] is None
        assert "الأساس صفر" in report["rows"]["revenue"]["note"]
