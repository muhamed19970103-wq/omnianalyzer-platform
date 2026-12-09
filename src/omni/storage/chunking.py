"""Out-of-core chunk scheduler.

The scheduler turns "process this table" into a sequence of batches whose
accounted size fits the memory budget. When even one batch would not fit, it
spills the table and streams batches back from disk; when a per-batch result is
itself too large to keep, it spills that too. The caller never sees a
``MemoryError``, and every decision is recorded on the budget's counters.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import pyarrow as pa

from omni.core.exceptions import OmniError
from omni.storage.budget import MemoryBudget, SpillFile, arrow_nbytes

MIN_BATCH_ROWS = 256
MAX_BATCH_ROWS = 250_000


class SchedulerError(OmniError):
    """Raised when no batch size can satisfy the budget."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-030", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(slots=True)
class BatchPlan:
    """How one table will be walked."""

    rows: int
    batch_rows: int
    batches: int
    bytes_per_row: int
    spilled: bool
    spill: SpillFile | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialise for the report and the audit trail."""
        return {
            "rows": self.rows,
            "batch_rows": self.batch_rows,
            "batches": self.batches,
            "bytes_per_row": self.bytes_per_row,
            "spilled": self.spilled,
        }


@dataclass(slots=True)
class ChunkScheduler:
    """Plans and executes budget-aware iteration over a table."""

    budget: MemoryBudget
    min_batch_rows: int = MIN_BATCH_ROWS
    max_batch_rows: int = MAX_BATCH_ROWS
    plans: list[BatchPlan] = field(default_factory=list)

    def bytes_per_row(self, table: pa.Table) -> int:
        """Average accounted bytes per row, at least one."""
        if table.num_rows == 0:
            return 1
        return max(1, int(arrow_nbytes(table)) // int(table.num_rows))

    def plan(self, table: pa.Table, *, share: float = 0.5) -> BatchPlan:
        """Choose a batch size that fits ``share`` of the remaining budget."""
        per_row = self.bytes_per_row(table)
        allowance = max(1, int(self.budget.available * share))
        rows_that_fit = max(1, allowance // per_row)
        batch_rows = max(self.min_batch_rows, min(self.max_batch_rows, rows_that_fit))
        spilled = False
        spill: SpillFile | None = None
        if arrow_nbytes(table) > self.budget.available:
            spill = self.budget.spill(table, tag="chunk")
            spilled = True
        batches = max(1, (table.num_rows + batch_rows - 1) // batch_rows)
        plan = BatchPlan(
            rows=table.num_rows,
            batch_rows=batch_rows,
            batches=batches,
            bytes_per_row=per_row,
            spilled=spilled,
            spill=spill,
        )
        self.plans.append(plan)
        return plan

    def batches(self, table: pa.Table, *, share: float = 0.5) -> Iterator[pa.Table]:
        """Yield batches that respect the budget, from memory or from disk."""
        plan = self.plan(table, share=share)
        source = plan.spill.read() if plan.spill is not None else table
        for offset in range(0, source.num_rows, plan.batch_rows):
            batch = source.slice(offset, plan.batch_rows)
            with self.budget.hold(arrow_nbytes(batch), what="batch"):
                yield batch

    def map_reduce(
        self,
        table: pa.Table,
        *,
        map_fn: Callable[[pa.Table], pa.Table],
        reduce_fn: Callable[[Sequence[pa.Table]], pa.Table],
        share: float = 0.5,
    ) -> pa.Table:
        """Apply ``map_fn`` per batch and combine with ``reduce_fn``.

        Partial results are spilled when they no longer fit, so the reduce step
        can be fed from disk on a small machine.
        """
        staged: list[tuple[pa.Table, bool]] = []
        for batch in self.batches(table, share=share):
            part = map_fn(batch)
            if self.budget.try_reserve(arrow_nbytes(part), what="partial"):
                staged.append((part, True))
            else:
                staged.append((self.budget.spill(part, tag="partial").read(), False))
        ordered: list[pa.Table] = []
        for part, reserved in staged:
            ordered.append(part)
            if reserved:
                self.budget.release(arrow_nbytes(part))
        if not ordered:
            return table.slice(0, 0)
        return reduce_fn(ordered)
