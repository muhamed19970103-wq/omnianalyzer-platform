"""Scenario analysis: cases against the base, with the effect stated."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from omni.business.cashflow import CashFlowError
from omni.business.scenarios import compare_cases, sensitivity

BASE = {"sales": "1000", "cost": "-600"}


def test_best_case_moves_total_by_a_known_amount() -> None:
    result = compare_cases(BASE, {"best": {"sales": "1.2"}})
    case = result.cases[0]
    assert result.base.total == Decimal("400.00")
    assert case.scenario.total == Decimal("600.00")
    assert case.delta_total == Decimal("200.00")
    assert case.delta_pct == Decimal("50.00")
    assert case.line_deltas == {
        "sales": Decimal("200.00"),
        "cost": Decimal("0.00"),
    }


def test_cases_keep_the_order_given() -> None:
    result = compare_cases(BASE, {"worst": {"sales": "0.8"}, "best": {"sales": "1.2"}})
    assert [c.scenario.name for c in result.cases] == ["worst", "best"]
    assert result.cases[0].delta_total == Decimal("-200.00")


def test_percent_is_none_when_the_base_total_is_zero() -> None:
    assert compare_cases({"a": "100", "b": "-100"}, {"x": {"a": "2"}}).cases[0].delta_pct is None


def test_unknown_line_and_empty_cases_are_refused() -> None:
    with pytest.raises(CashFlowError):
        compare_cases(BASE, {"x": {"marketing": "2"}})
    with pytest.raises(CashFlowError):
        compare_cases(BASE, {})


def test_sensitivity_scales_one_line() -> None:
    points = sensitivity(BASE, "sales", ["0.9", "1", "1.1"])
    assert [p.total for p in points] == [Decimal("300.00"), Decimal("400.00"), Decimal("500.00")]
    assert points[1].delta_total == 0


def test_to_dict_is_json_safe() -> None:
    json.dumps(compare_cases(BASE, {"best": {"sales": "1.2"}}).to_dict())
