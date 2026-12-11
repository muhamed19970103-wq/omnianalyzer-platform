"""The aggregation says what it did: the measure, the rows it could not place, the target.

Three ways a binned chart lied about its own numbers before this file existed:

* ``bin2d(..., agg="sum")`` without a column to sum computed ``count(*)`` and
  labelled the result ``bin(sum)`` — a chart that says it added up money and
  actually counted rows.
* A row with a missing coordinate was binned anyway: DuckDB's ``greatest()``
  ignores NULL, so the row landed in the first cell and was drawn at the corner
  as if it held the smallest value. Eight rows, two of them without a
  coordinate, drew six real rows plus two ghosts in the corner cell.
* ``lttb(target=2)`` returned every index it was given. On ten million points
  that is the freeze the function exists to prevent, dressed as a reduction.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from omni.viz.aggregate import MIN_LTTB_POINTS, bin2d, downsample_series, lttb

pytest.importorskip("duckdb")

import duckdb


@pytest.fixture
def frame() -> pd.DataFrame:
    """Six rows with coordinates, two without: one lost x, one lost y."""
    return pd.DataFrame(
        {
            "x": [1.0, 2.0, 3.0, 4.0, None, 6.0, 7.0, 8.0],
            "y": [1.0, 2.0, 3.0, 4.0, 5.0, None, 7.0, 8.0],
            "v": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0],
        }
    )


@pytest.fixture
def connection(frame: pd.DataFrame):
    engine = duckdb.connect()
    engine.register("src", frame)
    yield engine
    engine.close()


def test_a_sum_with_no_column_to_sum_is_refused(connection) -> None:
    """`agg="sum"` بلا `value_field` بيعدّ صفوف ويكتب «sum». بقى يرفض."""
    with pytest.raises(ValueError, match="value_field"):
        bin2d(connection, "x", "y", agg="sum", bins=(2, 2), source="src")
    with pytest.raises(ValueError, match="value_field"):
        bin2d(connection, "x", "y", agg="mean", bins=(2, 2), source="src")


def test_the_label_names_the_measure_that_was_computed(connection) -> None:
    """اللي مكتوب على الرسم هو اللي اتحسب: العدّ للعدّ، والجمع للجمع."""
    counted = bin2d(connection, "x", "y", bins=(2, 2), source="src")
    assert counted.labels[0] == "bin(count)"
    assert float(counted.frame["value"].sum()) == 6.0

    summed = bin2d(connection, "x", "y", value_field="v", agg="sum", bins=(2, 2), source="src")
    assert summed.labels[0] == "bin(sum)"
    # 10+20+30+40+70+80: the two rows without a coordinate carry no cell
    assert float(summed.frame["value"].sum()) == 250.0


def test_a_row_without_a_coordinate_is_not_a_point(connection) -> None:
    """الصف اللي ناقصه إحداثي مالوش مكان على المستوى: بيتشال ويتقال عدده."""
    result = bin2d(connection, "x", "y", bins=(2, 2), source="src")
    assert result.source_rows == 8
    assert int(result.frame["n"].sum()) == 6
    assert result.dropped_rows == 2
    assert "2 rows without coordinates" in result.labels
    # الخلية اللي كان بيسقط فيها الصف الناقص كانت بتجمع ٤؛ الصح ٢.
    assert int(result.frame["n"].max()) == 4
    assert not result.frame[["x", "y"]].isna().to_numpy().any()


def test_a_hexagon_bin_sits_inside_the_plane_it_bins() -> None:
    """مراكز الخلايا السداسية جوه المستوى، وكل نقطة في خلية قريبة منها.

    قبل الإصلاح مركز الخلية كان بيتزح بمقدار `0.5*q*stepy` — يعني لحد ٥٥ وحدة
    في مستوى عرضه ١٠٠، فالسداسي كان بيترسم بره البيانات.
    """
    generator = np.random.default_rng(7)
    xs = generator.uniform(0.0, 100.0, 4000)
    ys = generator.uniform(0.0, 100.0, 4000)
    engine = duckdb.connect()
    try:
        engine.register("src", pd.DataFrame({"x": xs, "y": ys}))
        result = bin2d(engine, "x", "y", bins=(40, 30), grid="hex", source="src")
    finally:
        engine.close()
    centres = result.frame[["x", "y"]].to_numpy()
    assert int(result.frame["n"].sum()) == 4000
    assert result.dropped_rows == 0
    # مركز خلية على الحد ممكن يقع نص خلية بره؛ ٥ وحدات سقف معقول، ٥٥ مش مركز خلية.
    assert centres[:, 0].min() > -5
    assert centres[:, 0].max() < 105
    assert centres[:, 1].min() > -5
    assert centres[:, 1].max() < 105
    squared = (xs[:, None] - centres[None, :, 0]) ** 2 + (ys[:, None] - centres[None, :, 1]) ** 2
    distances = np.sqrt(squared).min(axis=1)
    # خلية ٤٠×٣٠ على مستوى ١٠٠: نص قطر الخلية حوالين ٢.
    assert distances.max() < 4.0


def test_a_target_below_three_points_is_refused() -> None:
    """`target=2` كان بيرجّع كل النقاط (٢ مليون) — التجميد اللي الدالة بتمنعه."""
    x = np.arange(1000, dtype=float)
    y = np.sin(x / 10.0)
    for target in (0, 1, 2, -5):
        with pytest.raises(ValueError, match="at least"):
            lttb(x, y, target)
        with pytest.raises(ValueError, match="at least"):
            downsample_series(x, y, target)
    assert len(lttb(x, y, MIN_LTTB_POINTS)) == MIN_LTTB_POINTS
