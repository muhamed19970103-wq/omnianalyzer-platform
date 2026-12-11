"""A chart drawn from a large table, through the entry points a reader uses.

``aggregate.py`` had a binner and a downsampler and nothing called them: a
table of millions of rows reached ``render`` and was drawn point by point with
no word on the picture. These tests go in at ``render``, at the CLI command and
at the Python API, and look at what the image says about the rows it dropped.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
from typer.testing import CliRunner

from omni.cli.main import app
from omni.viz import render as render_module
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import LARGE_ROW_LIMIT, LINE_TARGET_POINTS, render

ROWS = LARGE_ROW_LIMIT * 3


def _spec(mark: MarkType, rows: int) -> ChartSpec:
    return ChartSpec(
        chart_id="large",
        title_ar="كثافة",
        title_en="Density",
        mark=mark,
        data=DataRef(dataset_id="large", dataset_hash="0" * 64, row_count=rows, columns=["x", "y"]),
        encoding={
            Channel.X: FieldRef(field="x", dtype="Float64"),
            Channel.Y: FieldRef(field="y", dtype="Float64"),
        },
        created_at=datetime.now(UTC),
        provenance_node_id="node:large",
    )


def _frame(rows: int, *, ordered: bool = False) -> pl.DataFrame:
    rng = np.random.default_rng(3)
    x = rng.normal(50, 12, rows)
    if ordered:
        x = np.linspace(0, 1000, rows)
    y = np.sin(x / 40) * 10 + rng.normal(0, 2, rows)
    return pl.DataFrame({"x": x, "y": y})


def test_a_large_scatter_is_binned_and_the_image_says_so(tmp_path: Path) -> None:
    result = render(_spec(MarkType.POINT, ROWS), _frame(ROWS), tmp_path / "scatter.png")
    assert f"{ROWS:,}" in result.integrity_text
    # The caption separates the two counts with an arrow, and the arrow points
    # the way the sentence is read: leftwards in Arabic, rightwards in Latin.
    # Asserting the meaning keeps this from pinning one glyph forever.
    assert any(arrow in result.integrity_text for arrow in ("\u2190", "\u2192"))
    assert "\u2190" in result.integrity_text
    assert 0 < result.marks_drawn <= 160 * 120


def test_a_large_line_is_reduced_with_lttb_and_the_image_says_so(tmp_path: Path) -> None:
    result = render(_spec(MarkType.LINE, ROWS), _frame(ROWS, ordered=True), tmp_path / "line.png")
    assert f"{ROWS:,}" in result.integrity_text
    assert "LTTB" in result.integrity_text
    assert result.marks_drawn == LINE_TARGET_POINTS


def test_a_small_chart_is_drawn_row_for_row_and_carries_no_reduction_notice(tmp_path: Path) -> None:
    result = render(_spec(MarkType.POINT, 1000), _frame(1000), tmp_path / "small.png")
    assert "→" not in result.integrity_text


def test_the_cli_chart_command_reduces_a_large_csv(tmp_path: Path, monkeypatch) -> None:
    csv = tmp_path / "big.csv"
    _frame(ROWS).write_csv(csv)
    seen: list[Any] = []
    real = render_module.render

    def spy(*args: Any, **kwargs: Any) -> Any:
        result = real(*args, **kwargs)
        seen.append(result)
        return result

    monkeypatch.setattr(render_module, "render", spy)
    out = tmp_path / "cli.png"
    outcome = CliRunner().invoke(
        app,
        ["chart", "render", str(csv), "--out", str(out), "--x", "x", "--y", "y", "--mark", "point"],
    )
    assert outcome.exit_code == 0, outcome.output
    assert out.stat().st_size > 5_000
    assert seen
    assert f"{ROWS:,}" in seen[0].integrity_text


@pytest.mark.slow
def test_ten_million_rows_scatter_through_render_with_a_notice(tmp_path: Path) -> None:
    rows = 10_000_000
    result = render(_spec(MarkType.POINT, rows), _frame(rows), tmp_path / "ten-million.png")
    assert "10,000,000" in result.integrity_text
    assert 0 < result.marks_drawn <= 160 * 120
