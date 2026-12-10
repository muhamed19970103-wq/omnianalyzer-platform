"""The same gate, for tables that reach analysis without going through import.

The import screen is one door into the analysis layers. There are others, and
they are the ones that leak: a saved dataset read back from Parquet, a batch a
connector pulled out of a customer's database, a table registered on a DuckDB
connection by a script, a frame built by hand in a notebook. A wrong table that
arrives by any of those routes produces the same wrong figure as a wrong file.

This module puts one gate in front of all of them. It takes whatever the caller
already holds - an Arrow table, a Polars frame, a pandas frame, a
``omni.dataset.Dataset``, an ``omni.api.LoadedTable``, a DuckDB table, or plain
columns and rows - reads it through the same :func:`inspect_table` the file path
uses, and answers with the same :class:`ImportVerdict`. Nothing is re-implemented
per source, so the rules cannot drift apart between doors.

:func:`gated` is the one-line wiring for an analysis entry function::

    from omni.validation.datasets import gated

    profile_table = gated(profile_table)

After that, a table with an unreadable money column raises before the profiler
runs, and a clean table passes through untouched.

``ENTRY_PATHS`` below is the list of doors this module knows about, with the
honest status of each: which ones a test drives through this gate, and which ones
still have no call site because the file that would hold it is not mine.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from omni.validation.findings import Finding
from omni.validation.imports import ImportVerdict, finish_verdict, inspect_table
from omni.validation.ledger import DecisionLedger

#: How many rows the gate reads from a table it was handed whole. The row count
#: it reports is the table's own, so the cap is a scan limit, never a claim.
SCAN_ROWS: Final[int] = 500

#: Statuses a door can be in. "gated" means a test drives it through this module.
GATED: Final[str] = "gated"
NOT_WIRED: Final[str] = "not-wired"


@dataclass(frozen=True, slots=True)
class EntryPath:
    """One way a table can reach the analysis layers."""

    name: str
    where: str
    status: str
    test: str
    note_ar: str

    def to_dict(self) -> dict[str, Any]:
        """Plain data, so the list can be reported without being retyped."""
        return {
            "name": self.name,
            "where": self.where,
            "status": self.status,
            "test": self.test,
            "note_ar": self.note_ar,
        }


#: Every door into analysis this module knows, and where each one stands.
ENTRY_PATHS: Final[tuple[EntryPath, ...]] = (
    EntryPath(
        name="import-preview",
        where="omni.imports.service.preview",
        status=NOT_WIRED,
        test="tests/test_validation_imports.py::TestTheDoorItself",
        note_ar="البوابة جاهزة ومختبرة، والنداء محتاج سطر في ملف مش بتاعي",
    ),
    EntryPath(
        name="import-execute",
        where="omni.imports.service.execute",
        status=NOT_WIRED,
        test="tests/test_validation_imports.py::TestTheDoorItself",
        note_ar="نفس السطر، قبل تسجيل الجدول على الاتصال",
    ),
    EntryPath(
        name="saved-dataset",
        where="omni.dataset.load_csv / load_parquet",
        status=GATED,
        test="test_a_saved_dataset_is_checked_before_analysis",
        note_ar="الجدول المحفوظ بيعدّي check_dataset قبل أي تحليل",
    ),
    EntryPath(
        name="api-loaded-table",
        where="omni.api.load_table -> profile_table",
        status=GATED,
        test="test_a_loaded_table_from_the_api_is_checked",
        note_ar="نفس البوابة على LoadedTable قبل التوصيف",
    ),
    EntryPath(
        name="duckdb-relation",
        where="omni.imports.service.execute / omni.storage",
        status=GATED,
        test="test_a_duckdb_table_is_checked_before_analysis",
        note_ar="الجدول المسجّل على اتصال DuckDB بيتقرأ ويعدّي البوابة",
    ),
    EntryPath(
        name="connector-batch",
        where="omni.connectors.*",
        status=GATED,
        test="test_a_connector_style_frame_is_checked",
        note_ar="دفعة الموصل بتوصل DataFrame، وبتعدّي نفس الفحص",
    ),
    EntryPath(
        name="analysis-call-site",
        where="any analysis entry function",
        status=GATED,
        test="test_the_decorator_stops_the_analysis_function_before_it_runs",
        note_ar="gated() بتحط البوابة على الدالة نفسها من غير ما تتعدّل",
    ),
)


def _quote(name: str) -> str:
    """Quote an SQL identifier the way DuckDB reads it back."""
    return '"' + name.replace('"', '""') + '"'


def _arrow_rows(table: Any, limit: int) -> tuple[tuple[str, ...], list[tuple[Any, ...]], int]:
    columns = tuple(str(name) for name in table.column_names)
    total = int(table.num_rows)
    rows = [tuple(record.values()) for record in table.slice(0, limit).to_pylist()]
    return columns, rows, total


def _polars_rows(frame: Any, limit: int) -> tuple[tuple[str, ...], list[tuple[Any, ...]], int]:
    columns = tuple(str(name) for name in frame.columns)
    total = frame.height
    rows = [tuple(row) for row in frame.head(limit).rows()]
    return columns, rows, total


def _pandas_rows(frame: Any, limit: int) -> tuple[tuple[str, ...], list[tuple[Any, ...]], int]:
    columns = tuple(str(name) for name in frame.columns)
    total = len(frame.index)
    rows = [tuple(record) for record in frame.head(limit).itertuples(index=False, name=None)]
    return columns, rows, total


def _mapping_rows(
    records: Sequence[Mapping[str, Any]], limit: int
) -> tuple[tuple[str, ...], list[tuple[Any, ...]], int]:
    columns: list[str] = []
    for record in records:
        for key in record:
            if key not in columns:
                columns.append(str(key))
    rows = [tuple(record.get(column) for column in columns) for record in records[:limit]]
    return tuple(columns), rows, len(records)


def shape_of(
    table: Any, *, limit: int = SCAN_ROWS
) -> tuple[tuple[str, ...], list[tuple[Any, ...]], int]:
    """Read any table-like object as columns, rows and its own row count.

    The shapes this understands are the ones the layers below analysis actually
    hand over. An object it does not recognise raises instead of guessing: a gate
    that silently passes an unknown shape is not a gate.
    """
    if hasattr(table, "column_names") and hasattr(table, "to_pylist"):
        return _arrow_rows(table, limit)
    if hasattr(table, "columns") and hasattr(table, "height") and hasattr(table, "rows"):
        return _polars_rows(table, limit)
    if hasattr(table, "columns") and hasattr(table, "itertuples"):
        return _pandas_rows(table, limit)
    if hasattr(table, "table") and hasattr(table.table, "column_names"):
        return _arrow_rows(table.table, limit)
    if hasattr(table, "frame") and hasattr(table.frame, "columns"):
        return _polars_rows(table.frame, limit)
    if isinstance(table, (list, tuple)) and table and isinstance(table[0], Mapping):
        return _mapping_rows(list(table), limit)
    raise TypeError(
        "this table shape is not one the gate can read: "
        f"{type(table).__module__}.{type(table).__qualname__}"
    )


def check_table(
    columns: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    *,
    subject: str,
    kind: str = "table",
    delimiter: str | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
    ledger: DecisionLedger | None = None,
) -> ImportVerdict:
    """Check a table that is already in memory, before analysis reads it."""
    found, notes, checks = inspect_table(
        columns,
        rows,
        subject=subject,
        delimiter=delimiter,
        money_columns=money_columns,
        date_columns=date_columns,
    )
    return finish_verdict(
        subject=subject,
        found=found,
        notes=notes,
        checks=checks,
        kind=kind,
        ledger=ledger,
        row_count=len(rows),
        columns=columns,
    )


def check_frame(
    frame: Any,
    *,
    subject: str = "table",
    kind: str = "frame",
    limit: int = SCAN_ROWS,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
    ledger: DecisionLedger | None = None,
) -> ImportVerdict:
    """Check an Arrow, Polars or pandas frame, or a list of records."""
    columns, rows, total = shape_of(frame, limit=limit)
    found, notes, checks = inspect_table(
        columns,
        rows,
        subject=subject,
        money_columns=money_columns,
        date_columns=date_columns,
    )
    if total > len(rows):
        notes.append(f"اتفحص أول {len(rows)} صف من {total}؛ العدد الكلي هو اللي في التقرير")
    return finish_verdict(
        subject=subject,
        found=found,
        notes=notes,
        checks=checks,
        kind=kind,
        ledger=ledger,
        row_count=total,
        columns=columns,
    )


def check_dataset(
    dataset: Any,
    *,
    subject: str | None = None,
    ledger: DecisionLedger | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
) -> ImportVerdict:
    """Check an ``omni.dataset.Dataset`` (or anything holding an Arrow table)."""
    label = subject or str(getattr(dataset, "label", "dataset"))
    dataset_id = str(getattr(dataset, "dataset_id", ""))
    name = f"{label}:{dataset_id}" if dataset_id else label
    return check_frame(
        dataset,
        subject=name,
        kind="dataset",
        ledger=ledger,
        money_columns=money_columns,
        date_columns=date_columns,
    )


def check_relation(
    connection: Any,
    table_name: str,
    *,
    subject: str | None = None,
    limit: int = SCAN_ROWS,
    ledger: DecisionLedger | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
) -> ImportVerdict:
    """Check a table registered on a DuckDB connection, as the storage layer holds it."""
    label = subject or table_name
    described = connection.execute(f"describe {_quote(table_name)}").fetchall()
    columns = tuple(str(row[0]) for row in described)
    cursor = connection.execute(f"select * from {_quote(table_name)} limit {int(limit)}")  # noqa: S608
    rows = [tuple(row) for row in cursor.fetchall()]
    total = int(connection.execute(f"select count(*) from {_quote(table_name)}").fetchone()[0])  # noqa: S608
    found, notes, checks = inspect_table(
        columns,
        rows,
        subject=label,
        money_columns=money_columns,
        date_columns=date_columns,
    )
    if total > len(rows):
        notes.append(f"اتفحص أول {len(rows)} صف من {total}؛ العدد الكلي هو اللي في التقرير")
    return finish_verdict(
        subject=label,
        found=found,
        notes=notes,
        checks=checks,
        kind="relation",
        ledger=ledger,
        row_count=total,
        columns=columns,
    )


def verdict_for(
    table: Any,
    *,
    subject: str | None = None,
    ledger: DecisionLedger | None = None,
    limit: int = SCAN_ROWS,
) -> ImportVerdict | None:
    """The verdict for a table-like argument, or ``None`` when it is not one.

    ``None`` is the answer for every argument that is not a table, so a decorated
    function can be called with numbers, strings or connections and only the
    table it is handed is judged.
    """
    label = subject or str(getattr(table, "name", None) or getattr(table, "label", "table"))
    if isinstance(table, (str, bytes, int, float, bool)) or table is None:
        return None
    if not (
        hasattr(table, "column_names")
        or hasattr(table, "columns")
        or hasattr(table, "table")
        or hasattr(table, "frame")
        or (isinstance(table, (list, tuple)) and table and isinstance(table[0], Mapping))
    ):
        return None
    try:
        return check_frame(table, subject=label, ledger=ledger, limit=limit)
    except TypeError:
        return None


def gated(
    func: Callable[..., Any] | None = None,
    *,
    ledger: DecisionLedger | None = None,
    limit: int = SCAN_ROWS,
) -> Callable[..., Any]:
    """Wrap an analysis entry function so its table is checked before it runs.

    The wrapper looks at the arguments it was given, checks the first one that is
    a table, and raises :class:`omni.validation.imports.ImportRejectedError` with
    the Arabic sentence before the function body executes. It works as ``@gated``
    or ``@gated(ledger=book)``, and it does not change the function's signature or
    its return value.
    """

    def decorate(inner: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(inner)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            for argument in args:
                verdict = verdict_for(argument, ledger=ledger, limit=limit)
                if verdict is not None:
                    verdict.raise_if_rejected()
                    break
            return inner(*args, **kwargs)

        return wrapper

    if func is not None:
        return decorate(func)
    return decorate


def gate_all(
    tables: Iterable[tuple[str, Any]], *, ledger: DecisionLedger | None = None
) -> tuple[ImportVerdict, ...]:
    """Check several named tables, and stop at the first one that is rejected."""
    verdicts: list[ImportVerdict] = []
    for name, table in tables:
        verdict = check_frame(table, subject=name, ledger=ledger)
        verdicts.append(verdict)
        verdict.raise_if_rejected()
    return tuple(verdicts)


__all__ = [
    "ENTRY_PATHS",
    "GATED",
    "NOT_WIRED",
    "SCAN_ROWS",
    "EntryPath",
    "check_dataset",
    "check_frame",
    "check_relation",
    "check_table",
    "gate_all",
    "gated",
    "shape_of",
    "verdict_for",
]


def _findings_of(verdict: ImportVerdict) -> tuple[Finding, ...]:
    """The findings behind a verdict, for a caller that wants them directly."""
    return verdict.report.findings
