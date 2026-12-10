"""Join, group, pivot and window over frames larger than memory.

Every operation runs on a Polars ``LazyFrame`` and is collected with the
streaming engine, so the frame is processed in batches instead of being held
whole. Money is summed as ``Decimal``: a float sum of 0.1 and 0.2 is 0.30000000000000004,
and an audit total that drifts by a piastre is a wrong total.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import polars as pl

Aggregation = Literal["sum", "mean", "min", "max", "count", "n_unique", "std", "median"]
WindowOperation = Literal["share", "running_sum", "rank", "row_number", "lag", "lead"]
JoinHow = Literal["inner", "left", "outer", "semi", "anti"]
Validation = Literal["one_to_one", "many_to_one", "one_to_many"]

#: Polars expressions for each supported aggregation.
_AGGREGATIONS: dict[str, Any] = {
    "sum": pl.sum,
    "mean": pl.mean,
    "min": pl.min,
    "max": pl.max,
    "count": pl.len,
    "n_unique": pl.n_unique,
    "std": pl.std,
    "median": pl.median,
}


class DuplicateKeyError(ValueError):
    """A join promised a unique key and the data did not hold one."""


def scan(pattern: str | Path) -> pl.LazyFrame:
    """Open a Parquet file or a glob of parts as a lazy frame, without reading it."""
    target = Path(pattern)
    if target.is_dir():
        return pl.scan_parquet(str(target / "*.parquet"))
    return pl.scan_parquet(str(target))


def collect(lazy: pl.LazyFrame) -> pl.DataFrame:
    """Run a lazy plan with the streaming engine so memory stays bounded."""
    return lazy.collect(engine="streaming")


def group(
    frame: pl.DataFrame | pl.LazyFrame,
    *,
    by: str | Sequence[str],
    aggregations: Mapping[str, Sequence[Aggregation]],
) -> pl.DataFrame:
    """Group by one or more columns and aggregate named columns.

    ``aggregations`` maps a column name to the operations to apply, in order, so
    the result column names are ``<column>_<operation>`` and never depend on dict
    ordering of a set.
    """
    keys = [by] if isinstance(by, str) else list(by)
    expressions: list[Any] = [pl.len().alias("rows")]
    for column, operations in aggregations.items():
        for operation in operations:
            function = _AGGREGATIONS.get(operation)
            if function is None:
                raise ValueError(f"unknown aggregation {operation!r}")
            alias = f"{column}_{operation}"
            expressions.append(
                function().alias(alias) if operation == "count" else function(column).alias(alias)
            )
    lazy = frame.lazy() if isinstance(frame, pl.DataFrame) else frame
    return collect(lazy.group_by(keys).agg(expressions).sort(keys))


def pivot(
    frame: pl.DataFrame | pl.LazyFrame,
    *,
    index: str | Sequence[str],
    columns: str,
    values: str,
    aggregation: Aggregation = "sum",
) -> pl.DataFrame:
    """Pivot long rows into wide columns, aggregating duplicates."""
    function = _AGGREGATIONS.get(aggregation)
    if function is None:
        raise ValueError(f"unknown aggregation {aggregation!r}")
    lazy = frame.lazy() if isinstance(frame, pl.DataFrame) else frame
    keys = [index] if isinstance(index, str) else list(index)
    return collect(lazy.group_by([*keys, columns]).agg(function(values).alias(values))).pivot(
        on=columns, index=keys, values=values, aggregate_function="first"
    )


def window(
    frame: pl.DataFrame | pl.LazyFrame,
    *,
    column: str,
    partition_by: str | Sequence[str] | None = None,
    operation: WindowOperation = "share",
    order_by: str | None = None,
    alias: str | None = None,
) -> pl.DataFrame:
    """Add a windowed column: share of partition, running total, rank or shift.

    ``share`` and ``running_sum`` need no order. ``rank``, ``row_number``, ``lag``
    and ``lead`` need ``order_by``, because "previous row" has no meaning without
    an order.
    """
    keys = (
        None
        if partition_by is None
        else ([partition_by] if isinstance(partition_by, str) else list(partition_by))
    )
    name = alias or f"{column}_{operation}"
    values = pl.col(column)
    if operation in {"share", "running_sum"}:
        over = values.sum().over(keys) if keys else values.sum()
        expression = (
            (values / over).alias(name)
            if operation == "share"
            else values.cum_sum().over(keys).alias(name)
        )
    elif operation in {"rank", "row_number", "lag", "lead"}:
        if order_by is None:
            raise ValueError(f"{operation} needs order_by")
        if operation == "rank":
            expression = values.rank().over(keys).alias(name)
        elif operation == "row_number":
            expression = pl.int_range(1, pl.len() + 1).over(keys).alias(name)
        elif operation == "lag":
            expression = values.shift(1).over(keys).alias(name)
        else:
            expression = values.shift(-1).over(keys).alias(name)
    else:
        raise ValueError(f"unknown window operation {operation!r}")
    lazy = frame.lazy() if isinstance(frame, pl.DataFrame) else frame
    # Order first, then window: "the previous row" and "the running total" mean
    # nothing over an arbitrary row order, so the sort cannot come after.
    if order_by is not None:
        lazy = lazy.sort(order_by)
    return collect(lazy.with_columns(expression))


def join(
    left: pl.DataFrame | pl.LazyFrame,
    right: pl.DataFrame | pl.LazyFrame,
    *,
    on: str | Sequence[str],
    how: JoinHow = "inner",
    validate: Validation | None = None,
) -> pl.DataFrame:
    """Join two frames, optionally refusing a key that is not unique as promised.

    Every value of ``validate`` is enforced, on the side it names: ``many_to_one``
    and ``one_to_one`` read the right side, ``one_to_many`` and ``one_to_one`` read
    the left. A promise the function does not check is worse than no promise, so an
    unknown value is refused rather than silently ignored.
    """
    if validate not in {None, "one_to_one", "many_to_one", "one_to_many"}:
        raise ValueError(f"unknown join validation {validate!r}")
    keys = [on] if isinstance(on, str) else list(on)
    left_frame = left if isinstance(left, pl.DataFrame) else collect(left)
    right_frame = right if isinstance(right, pl.DataFrame) else collect(right)
    if validate in {"one_to_one", "many_to_one"}:
        duplicates = right_frame.group_by(keys).len().filter(pl.col("len") > 1)
        if duplicates.height:
            raise DuplicateKeyError(
                f"right side key {keys} has {duplicates.height} duplicated values"
            )
    if validate in {"one_to_one", "one_to_many"}:
        duplicates = left_frame.group_by(keys).len().filter(pl.col("len") > 1)
        if duplicates.height:
            raise DuplicateKeyError(
                f"left side key {keys} has {duplicates.height} duplicated values"
            )
    return left_frame.join(right_frame, on=keys, how=how)


def money_sum(
    frame: pl.DataFrame | pl.LazyFrame,
    *,
    column: str,
    by: str | Sequence[str] | None = None,
) -> Decimal | dict[str, Decimal]:
    """Sum a money column exactly, overall or per group.

    Each value is read as text and summed as ``Decimal``, so the total is the sum
    a person would write down, not the nearest binary float.
    """
    keys = None if by is None else ([by] if isinstance(by, str) else list(by))
    data = frame if isinstance(frame, pl.DataFrame) else collect(frame)
    if keys is None:
        return sum((Decimal(str(value)) for value in data[column].to_list()), Decimal("0"))
    totals: dict[str, Decimal] = {}
    for row in data.group_by(keys).agg(pl.col(column)).sort(keys).iter_rows():
        total = sum((Decimal(str(value)) for value in row[-1]), Decimal("0"))
        label = "|".join(str(part) for part in row[: len(keys)])
        totals[label] = total
    return totals
