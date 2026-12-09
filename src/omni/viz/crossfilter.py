"""Cross-filtering that runs in the database, not in the browser.

A click on a bar becomes a WHERE clause. Every other widget is recomputed from
the same filtered source, so the numbers on screen always describe the same
rows. Clicking through opens those rows themselves, which is the difference
between a dashboard and a picture of one.
"""

# Field names reach SQL only through identifier(); every value is a bound
# parameter. See omni.viz.aggregate for the guard.
# ruff: noqa: S608

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import duckdb
import pandas as pd

from omni.viz.aggregate import AggregationResult, bin2d, identifier, scalar
from omni.viz.dashboard import Selection

__all__ = ["CrossFilterEngine", "DashboardFrames", "FilterTiming"]

# Rows the slice may hold before timed() goes back to querying the source per widget.
SLICE_ROW_CAP = 3_000_000


@dataclass(frozen=True)
class DashboardFrames:
    """Every widget's data from one pass over the filtered rows."""

    categories: pd.DataFrame
    bins: pd.DataFrame
    rows: int
    total: float


@dataclass(frozen=True)
class FilterTiming:
    """One measurement, named so a report can quote it."""

    operation: str
    elapsed_ms: float
    rows_in: int
    rows_out: int


class CrossFilterEngine:
    """Applies selections to a registered DuckDB source."""

    def __init__(self, connection: duckdb.DuckDBPyConnection, source: str = "src") -> None:
        """Bind the engine to a connection and the view holding the rows."""
        self._connection = connection
        self._source = source

    def where(self, selections: Sequence[Selection]) -> tuple[str, list[Any]]:
        """Build the WHERE clause and its parameters for a set of selections."""
        clauses: list[str] = []
        params: list[Any] = []
        for selection in selections:
            identifier(selection.field)
            if selection.values:
                placeholders = ", ".join("?" for _ in selection.values)
                clauses.append(f"{selection.field} IN ({placeholders})")
                params.extend(selection.values)
            if selection.low is not None:
                clauses.append(f"{selection.field} >= ?")
                params.append(selection.low)
            if selection.high is not None:
                clauses.append(f"{selection.field} <= ?")
                params.append(selection.high)
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def count(self, selections: Sequence[Selection] = ()) -> int:
        """How many rows survive the selections."""
        clause, params = self.where(selections)
        return int(scalar(self._connection, f"SELECT count(*) FROM {self._source}{clause}", params))

    def group_counts(
        self,
        field: str,
        selections: Sequence[Selection] = (),
        *,
        exclude_field: str | None = None,
        limit: int = 50,
    ) -> pd.DataFrame:
        """Counts per category, optionally ignoring the selection on this field.

        ``exclude_field`` is what keeps a bar chart usable while you filter it:
        the chart you clicked keeps showing all its bars, dimmed, instead of
        collapsing to the one bar that is selected.
        """
        field = identifier(field)
        kept = [item for item in selections if item.field != exclude_field]
        clause, params = self.where(kept)
        query = (
            f"SELECT {field} AS category, count(*) AS n FROM {self._source}{clause} "
            f"GROUP BY 1 ORDER BY 2 DESC LIMIT ?"
        )
        return self._connection.execute(query, [*params, limit]).df()

    def binned(
        self,
        x_field: str,
        y_field: str,
        selections: Sequence[Selection] = (),
        *,
        bins: tuple[int, int] = (120, 90),
        exclude_field: str | None = None,
    ) -> AggregationResult:
        """Two-dimensional bins over the filtered rows."""
        kept = [item for item in selections if item.field != exclude_field]
        x_field = identifier(x_field)
        y_field = identifier(y_field)
        clause, params = self.where(kept)
        named_clause = clause
        for index in range(len(params)):
            named_clause = named_clause.replace("?", f"$w{index}", 1)
        return bin2d(
            self._connection,
            x_field,
            y_field,
            bins=bins,
            source=self._source,
            where=named_clause,
            where_params=params,
        )

    def rows(
        self,
        selections: Sequence[Selection] = (),
        *,
        limit: int = 200,
        columns: Sequence[str] | None = None,
    ) -> pd.DataFrame:
        """The rows behind a mark: the click-through a reader can audit."""
        clause, params = self.where(selections)
        projection = ", ".join(identifier(column) for column in columns) if columns else "*"
        return self._connection.execute(
            f"SELECT {projection} FROM {self._source}{clause} LIMIT ?", [*params, limit]
        ).df()

    def kpi(self, expression: str, selections: Sequence[Selection] = ()) -> float:
        """One aggregate over the filtered rows."""
        clause, params = self.where(selections)
        value = self._connection.execute(
            f"SELECT {expression} FROM {self._source}{clause}", params
        ).fetchone()
        return float(value[0]) if value and value[0] is not None else 0.0

    def refresh(
        self,
        selections: Sequence[Selection] = (),
        *,
        category_field: str = "region",
        x_field: str = "x",
        y_field: str = "y",
        value_field: str = "v",
        bins: tuple[int, int] = (120, 90),
    ) -> tuple[DashboardFrames, FilterTiming]:
        """Recompute every widget in one pass over the filtered rows.

        One scan with GROUPING SETS instead of one query per widget: the reader
        waits once, and every widget sees exactly the same rows.
        """
        category_field = identifier(category_field)
        x_field = identifier(x_field)
        y_field = identifier(y_field)
        value_field = identifier(value_field)
        clause, params = self.where(selections)
        for index in range(len(params)):
            clause = clause.replace("?", f"$w{index}", 1)
        named = {f"w{index}": value for index, value in enumerate(params)}
        rows_in = int(scalar(self._connection, f"SELECT count(*) FROM {self._source}"))
        bounds = self._connection.execute(
            f"SELECT min({x_field}), max({x_field}), min({y_field}), max({y_field}) "
            f"FROM {self._source}{clause}",
            named,
        ).fetchone()
        if bounds is None or bounds[0] is None:
            empty = pd.DataFrame(columns=["category", "n"])
            return DashboardFrames(
                empty, pd.DataFrame(columns=["x", "y", "n"]), 0, 0.0
            ), FilterTiming("dashboard_refresh", 0.0, rows_in, 0)
        min_x, max_x, min_y, max_y = (float(value) for value in bounds)
        span_x = (max_x - min_x) or 1.0
        span_y = (max_y - min_y) or 1.0
        bins_x, bins_y = bins
        started = time.perf_counter()
        query = f"""
            WITH binned AS (
                SELECT
                    {category_field} AS category,
                    least(greatest(floor(({x_field} - $xmin) / $xspan * $binsx)::INT, 0),
                          $binsx - 1) AS xi,
                    least(greatest(floor(({y_field} - $ymin) / $yspan * $binsy)::INT, 0),
                          $binsy - 1) AS yi,
                    {value_field} AS v
                FROM {self._source}{clause}
            )
            SELECT
                CASE WHEN grouping(category) = 0 THEN category END AS category,
                CASE WHEN grouping(xi) = 0 THEN $xmin + (xi + 0.5) * $stepx END AS x,
                CASE WHEN grouping(yi) = 0 THEN $ymin + (yi + 0.5) * $stepy END AS y,
                count(*) AS n,
                sum(v) AS total
            FROM binned
            GROUP BY GROUPING SETS ((category), (xi, yi), ())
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
        combined = self._connection.execute(query, named).df()
        elapsed = (time.perf_counter() - started) * 1000.0
        categories = combined[combined["category"].notna() & combined["x"].isna()][
            ["category", "n"]
        ].reset_index(drop=True)
        binned = combined[combined["x"].notna()][["x", "y", "n"]].reset_index(drop=True)
        overall = combined[combined["category"].isna() & combined["x"].isna()]
        total_rows = int(overall["n"].iloc[0]) if not overall.empty else 0
        total_value = float(overall["total"].iloc[0]) if not overall.empty else 0.0
        frames = DashboardFrames(categories, binned, total_rows, total_value)
        return frames, FilterTiming("dashboard_refresh", elapsed, rows_in, total_rows)

    def timed(self, selections: Sequence[Selection]) -> tuple[list[Any], FilterTiming]:
        """Recompute a four-widget dashboard once and time the whole round.

        The mix is the one a real dashboard makes: two category counts, one
        two-dimensional binning, and one scalar KPI, all over the same rows.

        The filtered rows are decoded from the source once into a small temporary
        table, and the binning, the KPI and the unexcluded category count read
        that table. Before, each of them decoded the same columns from the file
        again (the binning three times: count, bounds, bins). The frames are the
        same; the answer for a selection too large to hold falls back to the
        per-widget queries.
        """
        rows_in = self.count()
        started = time.perf_counter()
        frames = self._widgets_from_slice(selections)
        if frames is None:
            frames = [
                self.group_counts("region", selections, exclude_field="region"),
                self.group_counts("region", selections),
                self.binned("x", "y", selections),
                self.kpi("sum(v)", selections),
            ]
        elapsed = (time.perf_counter() - started) * 1000.0
        rows_out = self.count(selections)
        return frames, FilterTiming("dashboard_refresh", elapsed, rows_in, rows_out)

    def _widgets_from_slice(self, selections: Sequence[Selection]) -> list[Any] | None:
        """The four widgets over one materialised slice, or None when it is too big."""
        clause, params = self.where(selections)
        name = f"_omni_slice_{id(self):x}"
        self._connection.execute(
            f"CREATE OR REPLACE TEMP TABLE {name} AS "
            f"SELECT region, x, y, v FROM {self._source}{clause} LIMIT {SLICE_ROW_CAP}",
            params,
        )
        try:
            held = int(scalar(self._connection, f"SELECT count(*) FROM {name}"))
            if held >= SLICE_ROW_CAP:
                return None
            sliced = CrossFilterEngine(self._connection, name)
            return [
                self.group_counts("region", selections, exclude_field="region"),
                sliced.group_counts("region"),
                sliced.binned("x", "y"),
                sliced.kpi("sum(v)"),
            ]
        finally:
            self._connection.execute(f"DROP TABLE IF EXISTS {name}")
