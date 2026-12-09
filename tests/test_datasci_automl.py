"""AutoML-style baseline selection: chosen on folds, reported once on held-out rows."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from omni.datasci.automl import AutoMlError, select_baseline


def _series(values: list[int]) -> list[dict]:
    return [{"ts": i, "value": v} for i, v in enumerate(values)]


def test_a_straight_line_picks_the_trend_with_zero_error() -> None:
    report = select_baseline(_series([2 * t + 1 for t in range(20)]))
    assert report.winner == "trend"
    assert report.holdout_mae == 0
    assert report.leaderboard[0].mae == 0
    assert report.holdout_rows == 4
    assert report.selection_rows == 16


def test_a_constant_series_ties_and_the_name_breaks_the_tie() -> None:
    report = select_baseline(_series([5] * 20))
    assert report.winner == "last"
    assert report.leaderboard[0].mae == 0


def test_a_seasonal_pattern_picks_the_seasonal_naive() -> None:
    report = select_baseline(_series([10, 20, 30, 40] * 6), season=4)
    assert report.winner == "seasonal_naive"
    assert report.holdout_mae == 0


def test_the_holdout_is_never_used_to_choose() -> None:
    steady = [2 * t for t in range(16)]
    base = select_baseline(_series([*steady, 0, 0, 0, 0]))
    other = select_baseline(_series([*steady, 999, 999, 999, 999]))
    assert base.leaderboard == other.leaderboard
    assert base.winner == other.winner
    assert base.holdout_mae != other.holdout_mae


def test_input_order_does_not_matter() -> None:
    rows = _series([3 * t for t in range(20)])
    assert select_baseline(list(reversed(rows))) == select_baseline(rows)


def test_too_short_a_series_is_refused() -> None:
    with pytest.raises(AutoMlError):
        select_baseline(_series([1, 2, 3, 4, 5]))


def test_a_seasonal_candidate_needs_two_seasons() -> None:
    with pytest.raises(AutoMlError):
        select_baseline(_series(list(range(10))), season=8)


def test_a_float_value_is_refused() -> None:
    rows = _series(list(range(20)))
    rows[3]["value"] = 1.5
    with pytest.raises(AutoMlError):
        select_baseline(rows)


def test_report_is_json_safe_and_exact() -> None:
    payload = select_baseline(_series([2 * t + 1 for t in range(20)])).to_dict()
    json.dumps(payload)
    assert Decimal(payload["holdout_mae"]) == 0
