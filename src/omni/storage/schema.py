"""Column-name rules for a table that is about to be persisted.

Arrow lets two fields share one name, and a query can produce exactly that
(``SELECT a.amount, b.amount FROM ...``). Everything after the save keys columns
by name, so a duplicate name is a silent data loss waiting to happen:
``Table.to_pydict`` and ``Table.to_pylist`` keep one value per name and drop the
rest without a word, and the version row's column list ends up with two
identical headers. This module is the one place that refuses such a table
before it reaches storage.
"""

from __future__ import annotations

from typing import Any

import pyarrow as pa

from omni.core.exceptions import OmniError


class DuplicateColumnError(OmniError):
    """Raised when a table carries two columns with the same name."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-070", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def duplicate_columns(table: pa.Table) -> list[str]:
    """The names that appear more than once, in the order they first appear."""
    counts: dict[str, int] = {}
    for name in table.schema.names:
        counts[name] = counts.get(name, 0) + 1
    return [name for name, count in counts.items() if count > 1]


def require_unique_columns(table: pa.Table, *, where: str) -> None:
    """Refuse a table that cannot be saved without losing or renaming a column.

    Renaming here would be the other way out, and it is worse: a table that
    already holds a column the user aliased ``amount_2`` gets its own name
    rewritten to ``amount_2_2`` while the join's second ``amount`` takes
    ``amount_2``, so the header says one thing and means another. The query is
    the user's to fix, and an error says so.
    """
    duplicates = duplicate_columns(table)
    if not duplicates:
        return
    names = ", ".join(repr(name) for name in duplicates)
    raise DuplicateColumnError(
        f"{where} has more than one column named {names}; alias them in the query "
        f"(for example SELECT a.amount AS a_amount, b.amount AS b_amount) and save again",
        context={"duplicates": duplicates, "columns": table.schema.names, "where": where},
    )
