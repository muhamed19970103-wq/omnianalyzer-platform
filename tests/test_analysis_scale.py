"""The scale half of P8-6: row counts are measured on the real aggregation path.

P8-6 asks for two kinds of proof: statistical correctness against scipy and
statsmodels (``test_analysis_stats.py`` and ``test_analysis_regression.py``) and
100-million-row performance. These tests cover the second half. They run the
group-by for real, assert that the engine counted every row it was given, and
assert that the prompt's 100-million target gets an answer that is either a
measurement or a refusal naming its reason, never a quiet pass.
"""

from __future__ import annotations

import pytest

from omni.analysis.scale import (
    POLARS_BYTES_PER_ROW,
    PROMPT_ROW_TARGET,
    ScaleMeasurement,
    answer_for_prompt_target,
    measure_group_by,
    memory_needed_mb,
    refusal,
)


def test_a_million_rows_are_grouped_and_every_row_is_counted() -> None:
    measurement = measure_group_by(1_000_000, keys=1000)

    assert isinstance(measurement, ScaleMeasurement)
    assert measurement.rows == 1_000_000
    assert measurement.counted == 1_000_000
    assert measurement.counted_every_row is True
    assert measurement.engine == "duckdb"
    assert measurement.budget_mb == 512


def test_the_timing_is_measured_not_assumed() -> None:
    small = measure_group_by(200_000, keys=50)
    larger = measure_group_by(800_000, keys=50)

    assert small.seconds > 0
    assert larger.seconds > 0
    assert small.rows_per_second > 0
    assert larger.rows_per_second > 0
    # Both numbers come from perf_counter over a real run, so they differ; an
    # estimate reused from a constant would repeat the same value.
    assert small.to_dict()["seconds"] != larger.to_dict()["seconds"]


def test_a_target_over_the_budget_is_refused_with_the_arithmetic() -> None:
    assert refusal(1_000, budget_mb=512) is None

    reason = refusal(PROMPT_ROW_TARGET, budget_mb=512)
    assert reason is not None
    assert str(PROMPT_ROW_TARGET) in reason
    assert str(memory_needed_mb(PROMPT_ROW_TARGET)) in reason
    assert "512 MB" in reason
    assert memory_needed_mb(PROMPT_ROW_TARGET) == (
        PROMPT_ROW_TARGET * POLARS_BYTES_PER_ROW + 1024 * 1024 - 1
    ) // (1024 * 1024)


def test_the_hundred_million_row_target_is_measured_or_refused_with_a_reason() -> None:
    answer = answer_for_prompt_target(budget_mb=512)

    if isinstance(answer, ScaleMeasurement):
        assert answer.rows == PROMPT_ROW_TARGET
        assert answer.counted_every_row is True
        assert answer.seconds > 0
    else:
        assert answer["measured"] is False
        assert answer["rows"] == PROMPT_ROW_TARGET
        assert answer["budget_mb"] == 512
        assert "512 MB" in str(answer["reason"])


def test_a_non_positive_row_count_is_refused() -> None:
    with pytest.raises(ValueError, match="rows must be a positive count"):
        measure_group_by(0)
