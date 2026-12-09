"""A chart with too many categories folds them, says so, and stays fast."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import pytest
from tests.factories import chart_spec

from omni.viz import render
from omni.viz.categories import MAX_CATEGORIES, OTHER_LABEL, cap_categories


def rows(count: int) -> list[dict[str, object]]:
    """``count`` categories, each with a distinct amount."""
    return [{"month": f"INV-{index:05d}", "total": float(index + 1)} for index in range(count)]


def test_fifty_thousand_categories_draw_in_under_a_second(tmp_path: Path) -> None:
    spec = chart_spec()
    start = time.perf_counter()
    result = render.render(spec, rows(50_000), tmp_path / "wide.png")
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, f"50,000 categories took {elapsed:.2f}s"
    assert result.aggregation.applied is True
    assert result.aggregation.drawn == MAX_CATEGORIES + 1
    assert result.aggregation.hidden == 50_000 - MAX_CATEGORIES


def test_the_folded_row_carries_the_real_total(tmp_path: Path) -> None:
    spec = chart_spec()
    result = render.render(spec, rows(1_000), tmp_path / "wide.png")
    cap = result.aggregation
    expected_total = sum(float(index + 1) for index in range(1_000))
    assert cap.total_categories == 1_000
    assert cap.total_value == pytest.approx(expected_total)
    # what is drawn sums to the same total: nothing was dropped, only folded
    assert sum(result.values) == pytest.approx(expected_total)


def test_the_folded_row_is_named_in_arabic() -> None:
    frame, cap = cap_categories(pd.DataFrame(rows(100)), "month", "total")
    assert cap.applied is True
    label = frame["month"].tolist()[-1]
    assert label.startswith(OTHER_LABEL)
    assert f"{cap.hidden:,}" in label, f"the folded row must carry how many it stands for: {label}"
    assert frame["total"].tolist()[-1] == pytest.approx(cap.other_value)


def test_a_small_chart_is_untouched(tmp_path: Path) -> None:
    spec = chart_spec()
    result = render.render(spec, rows(12), tmp_path / "small.png")
    assert result.aggregation.applied is False
    assert result.aggregation.total_categories == 12
    assert len(result.boxes) == 12
    assert result.values == tuple(float(index + 1) for index in range(12))


def test_the_boundary_does_not_fold_what_fits(tmp_path: Path) -> None:
    spec = chart_spec()
    result = render.render(spec, rows(MAX_CATEGORIES + 1), tmp_path / "edge.png")
    assert result.aggregation.applied is False
    assert result.aggregation.total_categories == MAX_CATEGORIES + 1


def test_the_cap_payload_names_everything_it_hid(tmp_path: Path) -> None:
    spec = chart_spec()
    result = render.render(spec, rows(5_000), tmp_path / "wide.png")
    payload = result.aggregation.as_payload()
    assert payload["hidden"] == 5_000 - MAX_CATEGORIES
    assert payload["total_categories"] == 5_000
    assert payload["limit"] == MAX_CATEGORIES
    assert payload["total_value"] == pytest.approx(sum(float(i + 1) for i in range(5_000)))
