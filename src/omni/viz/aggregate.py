"""Aggregation for data too large to draw point by point.

Ten million points cannot be a scatter plot: the ink saturates, the browser
stalls, and the reader learns nothing. The pipeline bins the data in DuckDB and
draws the bins, so the picture stays honest as long as it says what it did. Every
result here carries the row counts and the method name that the chart's integrity
line has to print.
"""

# Every column name that reaches SQL passes through identifier() and every value
# is a bound parameter, so the query text carries no caller input.
# ruff: noqa: S608

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np

from omni.viz.models import Downsampling

#: LTTB needs both endpoints and at least one middle point.
MIN_LTTB_POINTS = 3

#: Column names are interpolated into SQL, so only a plain identifier is allowed
#: through. Values are always bound parameters; this guards the identifiers.
# A column name may be Arabic: letters (any script), digits and underscore.
# Anything a parser could read as syntax - quotes, semicolons, spaces - is refused.
IDENTIFIER = re.compile(r"^[^\W\d]\w*$", re.UNICODE)

__all__ = [
    "AggregationResult",
    "bin2d",
    "count_rows",
    "downsample_series",
    "identifier",
    "lttb",
    "register_parquet",
    "scalar",
]

#: Two-dimensional binning grids. Hex is computed on axial coordinates, so a
#: cell is a true hexagon rather than a rectangle pretending to be one.
Grid = Literal["rect", "hex"]


@dataclass(frozen=True)
class AggregationResult:
    """Binned data plus the statement the chart must carry."""

    frame: Any
    source_rows: int
    plotted_rows: int
    method: str
    labels: tuple[str, ...]
    elapsed_ms: float
    #: Rows the caller's slice had but that carry no coordinate to bin, so they
    #: are not drawn. They are counted, not swallowed: the integrity line says so.
    dropped_rows: int = 0

    def downsampling(self, target_points: int) -> Downsampling:
        """The declared reduction, ready for ``Integrity``."""
        return Downsampling(
            method="hexbin" if self.method == "hexbin" else "bin",
            target_points=target_points,
            source_points=self.source_rows,
        )


def identifier(name: object) -> str:
    """A column name as SQL: bare when it is plain, quoted when it is not.

    A real file names its columns in Arabic, with spaces, brackets and dots
    («طبقة نص», «المبلغ (ج.م)»). Refusing those names killed the window on a
    real invoice, and the name is not the user's mistake. Quoting keeps the
    exact name and still cannot carry SQL: the quote character is doubled
    inside the quotes, so the name stays one identifier.
    """
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError(f"{name!r} is not a column name")
    if IDENTIFIER.match(name):
        return name
    # The escaping itself is quote_name's job: one rule for how a name from a
    # file becomes SQL, even where the plain case stays bare for readability.
    from omni.core.sql_ident import quote_name  # noqa: PLC0415 - layer order

    return quote_name(name)


def scalar(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    params: Any = None,
) -> Any:
    """Run a one-row query and return its first column, refusing an empty result."""
    row = connection.execute(sql, params).fetchone()
    if row is None:
        raise ValueError(f"query returned no row: {sql}")
    return row[0]


def register_parquet(
    connection: duckdb.DuckDBPyConnection, path: str | Path, name: str = "src"
) -> None:
    """Expose a parquet file as a view under a fixed name."""
    if not IDENTIFIER.match(name):
        raise ValueError(f"{name!r} is not a plain view name")
    escaped = str(path).replace("'", "''")
    connection.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM read_parquet('{escaped}')")


def count_rows(
    connection: duckdb.DuckDBPyConnection,
    source: str = "src",
    *,
    where: str = "",
    where_params: Sequence[Any] = (),
) -> int:
    """Row count of the registered source, optionally over a filtered slice."""
    named = {f"w{index}": value for index, value in enumerate(where_params)}
    return int(scalar(connection, f"SELECT count(*) FROM {source}{where}", named))


def _bounds(
    connection: duckdb.DuckDBPyConnection,
    source: str,
    x_field: str,
    y_field: str,
    *,
    where: str = "",
    where_params: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    named = {f"w{index}": value for index, value in enumerate(where_params)}
    row = connection.execute(
        f"SELECT min({x_field}), max({x_field}), min({y_field}), max({y_field}) "
        f"FROM {source}{where}",
        named,
    ).fetchone()
    if row is None or row[0] is None:
        raise ValueError("source has no rows to bin")
    return float(row[0]), float(row[1]), float(row[2]), float(row[3])


def bin2d(
    connection: duckdb.DuckDBPyConnection,
    x_field: str,
    y_field: str,
    *,
    value_field: str | None = None,
    bins: tuple[int, int] = (160, 120),
    agg: Literal["count", "sum", "mean"] = "count",
    grid: Grid = "rect",
    source: str = "src",
    where: str = "",
    where_params: Sequence[Any] = (),
) -> AggregationResult:
    """Bin two numeric columns and aggregate inside each cell.

    The returned frame holds ``x``, ``y`` (cell centres), ``value`` and ``n``
    (rows per cell), so a chart can size or colour by either without a second
    pass. ``where`` lets a caller bin an already-filtered slice; its placeholders
    are named ``$w0``, ``$w1``... so they cannot collide with the binning
    parameters.
    """
    started = time.perf_counter()
    if agg != "count" and value_field is None:
        # A sum of nothing is not a count: the frame would hold counts and the
        # label would say "sum", which is a chart that lies about its own number.
        raise ValueError(f"agg={agg!r} needs a value_field; counting rows is not a {agg}")
    total = count_rows(connection, source, where=where, where_params=where_params)
    x_field = identifier(x_field)
    y_field = identifier(y_field)
    if value_field is not None:
        value_field = identifier(value_field)
    # A row with no coordinate has no place on the plane. DuckDB's greatest()
    # ignores NULL, so such a row used to land in the first cell and be drawn at
    # the corner as if it held the smallest value. It is left out here and
    # counted in dropped_rows instead.
    present = f"({x_field} IS NOT NULL AND {y_field} IS NOT NULL)"
    guard = f" AND {present}" if where else f" WHERE {present}"
    min_x, max_x, min_y, max_y = _bounds(
        connection, source, x_field, y_field, where=where, where_params=where_params
    )
    span_x = (max_x - min_x) or 1.0
    span_y = (max_y - min_y) or 1.0
    bins_x, bins_y = bins
    # the outer query only sees the binned rows, so a measure names the copied column
    measure = "count(*)" if value_field is None or agg == "count" else f"{agg}(v)"
    named: dict[str, Any] = {}
    for index, value in enumerate(where_params):
        named[f"w{index}"] = value
    if grid == "rect":
        sql = f"""
            WITH binned AS (
                SELECT
                    least(greatest(floor(({x_field} - $xmin) / $xspan * $binsx)::INT, 0),
                          $binsx - 1) AS xi,
                    least(greatest(floor(({y_field} - $ymin) / $yspan * $binsy)::INT, 0),
                          $binsy - 1) AS yi,
                    {value_field or "NULL"} AS v
                FROM {source}{where}{guard}
            )
            SELECT
                $xmin + (xi + 0.5) * $stepx AS x,
                $ymin + (yi + 0.5) * $stepy AS y,
                {measure} AS value,
                count(*) AS n
            FROM binned
            GROUP BY xi, yi
            ORDER BY xi, yi
        """
        named |= {
            "xmin": min_x,
            "ymin": min_y,
            "xspan": span_x,
            "yspan": span_y,
            "binsx": bins_x,
            "binsy": bins_y,
            "stepx": span_x / bins_x,
            "stepy": span_y / bins_y,
        }
        frame = connection.execute(sql, named).df()
        method = "bin"
    elif grid == "hex":
        # flat-top hexes on axial coordinates: two half-shifted rectangular grids,
        # and each point keeps the nearer centre
        sql = f"""
            WITH scaled AS (
                SELECT
                    ({x_field} - $xmin) / $xspan * $binsx AS fx,
                    ({y_field} - $ymin) / $yspan * $binsy AS fy,
                    {value_field or "NULL"} AS v
                FROM {source}{where}{guard}
            ),
            axial AS (
                -- pointy-top axial: fx = q + r/2, fy = r. Rounding q and r on
                -- their own is not the nearest hexagon; the cube round below
                -- rebuilds the component that was rounded furthest.
                SELECT
                    fx, fy,
                    fx - 0.5 * fy AS fq,
                    round(fx - 0.5 * fy) AS cq,
                    round(fy) AS cr,
                    round(-(fx - 0.5 * fy) - fy) AS cy,
                    abs(round(fx - 0.5 * fy) - (fx - 0.5 * fy)) AS dq,
                    abs(round(-(fx - 0.5 * fy) - fy) + (fx - 0.5 * fy) + fy) AS dy,
                    abs(round(fy) - fy) AS dr,
                    v
                FROM scaled
            ),
            hexed AS (
                SELECT
                    CASE
                        WHEN dq > dy AND dq > dr THEN -cy - cr
                        WHEN dy > dr THEN cq
                        ELSE cq
                    END AS q,
                    CASE
                        WHEN dq > dy AND dq > dr THEN cr
                        WHEN dy > dr THEN cr
                        ELSE -cq - cy
                    END AS r,
                    v
                FROM axial
            )
            SELECT
                $xmin + (q + 0.5 * r + 0.5) * $stepx AS x,
                $ymin + (r + 0.5) * $stepy AS y,
                {measure} AS value,
                count(*) AS n
            FROM hexed
            GROUP BY q, r
            ORDER BY q, r
        """
        named |= {
            "xmin": min_x,
            "ymin": min_y,
            "xspan": span_x,
            "yspan": span_y,
            "binsx": bins_x,
            "binsy": bins_y,
            "stepx": span_x / bins_x,
            "stepy": span_y / bins_y,
        }
        frame = connection.execute(sql, named).df()
        method = "hexbin"
    else:
        raise ValueError(f"unknown grid {grid!r}")

    elapsed = (time.perf_counter() - started) * 1000.0
    binned = int(frame["n"].sum()) if len(frame) else 0
    dropped = max(total - binned, 0)
    labels = [f"{method}({agg})"]
    if dropped:
        labels.append(f"{dropped} rows without coordinates")
    return AggregationResult(
        frame=frame,
        source_rows=total,
        plotted_rows=len(frame),
        method=method,
        labels=tuple(labels),
        elapsed_ms=elapsed,
        dropped_rows=dropped,
    )


def lttb(x: Sequence[float], y: Sequence[float], target: int) -> np.ndarray:
    """Largest-Triangle-Three-Buckets: keep the points that carry the shape.

    Returns the indices of the kept points. Endpoints are always kept, so a
    series never appears to start or end somewhere it did not.
    """
    x_values = np.asarray(x, dtype=float)
    y_values = np.asarray(y, dtype=float)
    if len(x_values) != len(y_values):
        raise ValueError("x and y must be the same length")
    if target < MIN_LTTB_POINTS:
        # Keeping every point would answer "draw two million points" with two
        # million points, which is the freeze this function exists to prevent.
        raise ValueError(f"target must be at least {MIN_LTTB_POINTS} points, not {target}")
    if target >= len(x_values):
        return np.arange(len(x_values))
    sampled = np.empty(target, dtype=int)
    sampled[0] = 0
    sampled[-1] = len(x_values) - 1
    every = (len(x_values) - 2) / (target - 2)
    a = 0
    for index in range(1, target - 1):
        start = int(np.floor((index - 1) * every)) + 1
        end = min(int(np.floor(index * every)) + 1, len(x_values) - 1)
        next_start = int(np.floor(index * every)) + 1
        next_end = min(int(np.floor((index + 1) * every)) + 1, len(x_values))
        if next_start >= next_end:
            next_start = next_end - 1
        avg_x = x_values[next_start:next_end].mean()
        avg_y = y_values[next_start:next_end].mean()
        candidates = slice(start, max(end, start + 1))
        areas = np.abs(
            (x_values[a] - avg_x) * (y_values[candidates] - y_values[a])
            - (x_values[a] - x_values[candidates]) * (avg_y - y_values[a])
        )
        a = start + int(np.argmax(areas))
        sampled[index] = a
    return sampled


def downsample_series(
    x: Sequence[float], y: Sequence[float], target: int
) -> tuple[np.ndarray, np.ndarray, Downsampling]:
    """Reduce a long series to ``target`` points and declare the reduction."""
    indices = lttb(x, y, target)
    source_points = len(np.asarray(x))
    return (
        np.asarray(x, dtype=float)[indices],
        np.asarray(y, dtype=float)[indices],
        Downsampling(method="lttb", target_points=len(indices), source_points=source_points),
    )
