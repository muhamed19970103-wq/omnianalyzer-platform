"""How many rows the relational path really aggregates, measured rather than assumed.

The prompt asks for 100-million-row performance as a *test*, not as a claim. This
module answers that question the only way it can be answered honestly on a small
machine: it runs a group-by over a generated row count, measures it with
``time.perf_counter``, and counts the rows the engine actually consumed. When a
target does not fit the declared memory budget, the answer is a refusal that
names the budget and the arithmetic behind it, never an extrapolation from a
smaller run.

Two engines are involved, and they are not interchangeable:

* :func:`measure_group_by` streams the rows through DuckDB, which generates them
  from ``range()`` and never holds the table in memory. This is the path that can
  reach very large row counts inside a fixed budget.
* :func:`fits_in_budget` answers the Polars question, because the in-memory
  analysis engines in this package (``relational.group`` and friends) materialise
  the frame. A row count that does not fit is refused by name.

Every measurement carries the row count it consumed, so a caller can assert that
the engine saw all the rows instead of trusting a timer.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import duckdb

#: The memory ceiling a measurement is allowed to ask DuckDB for, in megabytes.
#: It matches the budget the storage layer uses for its optimised paths.
DEFAULT_BUDGET_MB = 512

#: Bytes one row occupies in an in-memory Polars frame of this shape: a 64-bit
#: key, a 64-bit count and the string heap Polars keeps beside a string column.
#: Declared here so the budget arithmetic is visible instead of buried in a
#: magic number at the call site.
POLARS_BYTES_PER_ROW = 24

#: The row count the prompt names. It is a constant so the test that answers for
#: it and the report that records the answer cannot drift apart.
PROMPT_ROW_TARGET = 100_000_000


@dataclass(frozen=True, slots=True)
class ScaleMeasurement:
    """What one real run of a group-by over ``rows`` rows measured."""

    rows: int
    keys: int
    counted: int
    seconds: float
    engine: str
    budget_mb: int
    note: str = ""

    @property
    def rows_per_second(self) -> float:
        """Rows the engine consumed per second, from the measured wall clock."""
        return self.rows / self.seconds if self.seconds > 0 else 0.0

    @property
    def counted_every_row(self) -> bool:
        """Whether the group counts add up to the rows the engine was given."""
        return self.counted == self.rows

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view, with the measured numbers and no estimates."""
        return {
            "rows": self.rows,
            "keys": self.keys,
            "counted": self.counted,
            "counted_every_row": self.counted_every_row,
            "seconds": round(self.seconds, 6),
            "rows_per_second": round(self.rows_per_second, 1),
            "engine": self.engine,
            "budget_mb": self.budget_mb,
            "note": self.note,
        }


def measure_group_by(
    rows: int,
    *,
    keys: int = 1000,
    budget_mb: int = DEFAULT_BUDGET_MB,
) -> ScaleMeasurement:
    """Group ``rows`` generated rows by ``keys`` keys and measure it.

    The rows are produced by DuckDB's ``range()``, so the table is streamed and
    the measurement is bounded by ``budget_mb`` rather than by the machine's RAM.
    The returned measurement counts the rows the aggregation actually consumed;
    a run that silently dropped rows would fail :attr:`ScaleMeasurement.counted_every_row`.
    """
    if rows <= 0:
        raise ValueError("rows must be a positive count")
    if keys <= 0:
        raise ValueError("keys must be a positive count")
    if budget_mb <= 0:
        raise ValueError("budget_mb must be a positive count")

    connection = duckdb.connect(":memory:")
    try:
        connection.execute(f"SET memory_limit='{budget_mb}MB'")
        connection.execute("SET threads=1")
        started = time.perf_counter()
        result = connection.execute(
            "SELECT i % ? AS k, count(*) AS n FROM range(?) AS t(i) GROUP BY 1",
            [keys, rows],
        ).fetchall()
        seconds = time.perf_counter() - started
    finally:
        connection.close()

    counted = sum(int(row[1]) for row in result)
    return ScaleMeasurement(
        rows=rows,
        keys=keys,
        counted=counted,
        seconds=seconds,
        engine="duckdb",
        budget_mb=budget_mb,
        note="streamed from range(); no frame materialised",
    )


def memory_needed_mb(rows: int, *, bytes_per_row: int = POLARS_BYTES_PER_ROW) -> int:
    """The memory an in-memory frame of ``rows`` rows needs, in whole megabytes."""
    if rows < 0:
        raise ValueError("rows cannot be negative")
    return (rows * bytes_per_row + 1024 * 1024 - 1) // (1024 * 1024)


def refusal(
    rows: int,
    *,
    budget_mb: int = DEFAULT_BUDGET_MB,
    bytes_per_row: int = POLARS_BYTES_PER_ROW,
) -> str | None:
    """Why an in-memory run of ``rows`` rows is refused, or ``None`` if it fits."""
    needed = memory_needed_mb(rows, bytes_per_row=bytes_per_row)
    if needed <= budget_mb:
        return None
    return (
        f"{rows} rows need about {needed} MB in memory at {bytes_per_row} bytes per row, "
        f"above the {budget_mb} MB budget; the in-memory Polars path is not run for this "
        f"target and no throughput is claimed for it"
    )


def answer_for_prompt_target(
    *,
    budget_mb: int = DEFAULT_BUDGET_MB,
    rows: int = PROMPT_ROW_TARGET,
) -> ScaleMeasurement | dict[str, object]:
    """Measure the prompt's row target, or report the refusal that replaced it.

    A measurement when the streaming path can run it, otherwise a dictionary with
    ``measured: False``, the target, the budget and the reason. Callers can tell
    the two apart by type, and the honest answer is never an estimate.
    """
    try:
        return measure_group_by(rows, budget_mb=budget_mb)
    except (duckdb.Error, MemoryError) as error:  # the budget refused the run
        return {
            "measured": False,
            "rows": rows,
            "budget_mb": budget_mb,
            "reason": f"the run did not complete inside the {budget_mb} MB budget: {error}",
        }
