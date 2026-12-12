"""Column and dataset profiling.

Profiling answers what a table holds before anyone analyses it: how many rows,
which columns are empty, how many distinct values, the range, and, for money,
the sum and mean as ``Decimal`` rather than a binary float. Every number here is
computed by Polars over the whole frame; nothing is sampled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

import polars as pl

ColumnKind = Literal["numeric", "money", "text", "date", "boolean", "other"]


@dataclass(frozen=True, slots=True)
class ColumnProfile:
    """What one column holds."""

    name: str
    dtype: str
    kind: ColumnKind
    rows: int
    nulls: int
    distinct: int
    minimum: str | None = None
    maximum: str | None = None
    total: str | None = None
    mean: str | None = None
    median: str | None = None
    top_values: tuple[tuple[str, int], ...] = ()

    @property
    def null_share(self) -> float:
        """The share of rows that are null, from 0 to 1."""
        return self.nulls / self.rows if self.rows else 0.0

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "name": self.name,
            "dtype": self.dtype,
            "kind": self.kind,
            "rows": self.rows,
            "nulls": self.nulls,
            "null_share": round(self.null_share, 6),
            "distinct": self.distinct,
            "min": self.minimum,
            "max": self.maximum,
            "total": self.total,
            "mean": self.mean,
            "median": self.median,
            "top_values": [{"value": value, "count": count} for value, count in self.top_values],
        }


@dataclass(frozen=True, slots=True)
class DatasetProfile:
    """What a table holds, column by column."""

    rows: int
    columns: int
    duplicate_rows: int
    profiles: tuple[ColumnProfile, ...] = field(default_factory=tuple)

    def column(self, name: str) -> ColumnProfile:
        """The profile of one column, by name."""
        for profile in self.profiles:
            if profile.name == name:
                return profile
        raise KeyError(name)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "rows": self.rows,
            "columns": self.columns,
            "duplicate_rows": self.duplicate_rows,
            "profiles": [profile.to_dict() for profile in self.profiles],
        }


def _kind(dtype: pl.DataType) -> ColumnKind:
    """Classify a Polars dtype into a profiling kind."""
    if dtype == pl.Decimal:
        return "money"
    if dtype.is_numeric():
        return "numeric"
    if dtype in {pl.String, pl.Categorical, pl.Enum}:
        return "text"
    if dtype.is_temporal():
        return "date"
    if dtype == pl.Boolean:
        return "boolean"
    return "other"


def _text(value: Any) -> str | None:
    """Render a value as text without going through float for decimals."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def profile_column(frame: pl.DataFrame, name: str, *, top: int = 5) -> ColumnProfile:
    """Profile one column of a frame."""
    series = frame.get_column(name)
    kind = _kind(series.dtype)
    rows = len(series)
    nulls = int(series.null_count())
    distinct = int(series.n_unique())
    present = series.drop_nulls()
    minimum: str | None = None
    maximum: str | None = None
    total: str | None = None
    mean: str | None = None
    median: str | None = None
    top_values: tuple[tuple[str, int], ...] = ()

    if kind in {"numeric", "money", "date"} and len(present):
        minimum = _text(present.min())
        maximum = _text(present.max())
    if kind == "numeric" and len(present):
        # نفس حساب عمود الفلوس: Decimal مش float. 0.1 + 0.2 كان بيطلع
        # «0.30000000000000004» في تقرير العمود، وده رقم مش موجود في الملف.
        values = [Decimal(str(value)) for value in present.to_list()]
        total = format(sum(values, Decimal("0")), "f")
        mean = format(sum(values, Decimal("0")) / Decimal(len(values)), "f")
        ordered = sorted(values)
        middle = len(ordered) // 2
        median = format(
            ordered[middle]
            if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / Decimal(2),
            "f",
        )
    if kind == "money" and len(present):
        amounts = [Decimal(str(value)) for value in present.to_list()]
        total = format(sum(amounts, Decimal("0")), "f")
        mean = format(sum(amounts, Decimal("0")) / Decimal(len(amounts)), "f")
        ordered = sorted(amounts)
        middle = len(ordered) // 2
        median_value = (
            ordered[middle]
            if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / Decimal(2)
        )
        median = format(median_value, "f")
    if kind in {"text", "boolean"} and len(present):
        counts = present.value_counts(sort=True).head(top)
        top_values = tuple((_text(row[0]) or "", int(row[1])) for row in counts.iter_rows())
    return ColumnProfile(
        name=name,
        dtype=str(series.dtype),
        kind=kind,
        rows=rows,
        nulls=nulls,
        distinct=distinct,
        minimum=minimum,
        maximum=maximum,
        total=total,
        mean=mean,
        median=median,
        top_values=top_values,
    )


def profile_frame(frame: pl.DataFrame, *, top: int = 5) -> DatasetProfile:
    """Profile every column of a frame, and count exact duplicate rows."""
    rows = frame.height
    duplicates = rows - frame.unique().height
    return DatasetProfile(
        rows=rows,
        columns=frame.width,
        duplicate_rows=int(duplicates),
        profiles=tuple(profile_column(frame, name, top=top) for name in frame.columns),
    )
