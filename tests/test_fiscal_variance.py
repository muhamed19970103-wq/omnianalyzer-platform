"""Standard-cost variance: the two parts stay separate, and the identity holds."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.money import MoneyError
from omni.fiscal.settings import MoneySettings
from omni.fiscal.variance import (
    LABELS_AR,
    ON_STANDARD,
    UNFAVOURABLE,
    VarianceError,
    standard_cost_variance,
    variance_report,
)


def test_a_known_answer_splits_into_price_and_quantity() -> None:
    result = standard_cost_variance("10", "100", "11", "90")
    assert result["price_variance"] == "90.00"
    assert result["quantity_variance"] == "-100.00"
    assert result["total_variance"] == "-10.00"
    assert result["standard_cost"] == "1000.00"
    assert result["actual_cost"] == "990.00"


def test_the_two_parts_always_add_up_to_the_total() -> None:
    cases = [
        ("10", "100", "11", "90"),
        ("4.25", "8", "3.95", "9.5"),
        ("0.5", "1000", "0.55", "980"),
        ("12", "3", "12", "3"),
    ]
    for price, quantity, actual, used in cases:
        result = standard_cost_variance(price, quantity, actual, used)
        parts = Decimal(result["price_variance"]) + Decimal(result["quantity_variance"])
        assert parts + Decimal(result["rounding_residual"]) == Decimal(result["total_variance"])


def test_a_cost_above_standard_is_unfavourable_and_says_so_in_arabic() -> None:
    result = standard_cost_variance("10", "100", "12", "100")
    assert result["direction"] == UNFAVOURABLE
    assert result["direction_ar"] == LABELS_AR[UNFAVOURABLE]
    assert result["price_variance"] == "200.00"
    assert result["quantity_variance"] == "0.00"


def test_a_line_on_standard_has_no_variance_at_all() -> None:
    result = standard_cost_variance("7.5", "40", "7.5", "40")
    assert result["direction"] == ON_STANDARD
    assert result["direction_ar"] == LABELS_AR[ON_STANDARD]
    parts = {result["price_variance"], result["quantity_variance"], result["total_variance"]}
    assert parts == {"0.00"}


def test_a_rounding_difference_is_reported_not_folded_into_a_part() -> None:
    result = standard_cost_variance("1", "100", "1.00004", "100.004")
    assert result["price_variance"] == "0.00"
    assert result["quantity_variance"] == "0.00"
    assert result["total_variance"] == "0.01"
    assert result["rounding_residual"] == "0.01"


def test_the_project_rounding_law_is_used() -> None:
    result = standard_cost_variance(
        "10", "100", "11", "90", settings=MoneySettings(law="half_up", places=0)
    )
    assert result["price_variance"] == "90"
    assert result["settings"] == {"law": "half_up", "places": 0}


def test_a_float_is_refused_rather_than_converted() -> None:
    with pytest.raises(MoneyError):
        standard_cost_variance(10.0, "100", "11", "90")


def test_a_negative_figure_is_refused() -> None:
    with pytest.raises(VarianceError):
        standard_cost_variance("10", "-100", "11", "90")


def test_a_missing_figure_is_refused_by_name() -> None:
    line = {"label": "مواد", "standard_price": "10", "standard_quantity": "1", "actual_price": "11"}
    with pytest.raises(VarianceError, match="actual_quantity"):
        variance_report([line])


def test_the_report_keeps_every_line_and_names_the_ones_that_went_wrong() -> None:
    report = variance_report(
        [
            {
                "label": "مواد",
                "standard_price": "10",
                "standard_quantity": "100",
                "actual_price": "12",
                "actual_quantity": "100",
            },
            {
                "label": "عمالة",
                "standard_price": "20",
                "standard_quantity": "50",
                "actual_price": "19",
                "actual_quantity": "50",
            },
        ]
    )
    assert [line["label"] for line in report["lines"]] == ["مواد", "عمالة"]
    assert report["unfavourable_lines"] == ["مواد"]
    assert report["favourable_lines"] == ["عمالة"]
    assert report["totals"]["price_variance"] == "150.00"
    assert report["totals"]["total_variance"] == "150.00"


def test_an_empty_report_is_refused() -> None:
    with pytest.raises(VarianceError):
        variance_report([])
