"""An immutable dataset over Apache Arrow.

Every operation returns a **new** dataset; nothing is mutated in place. Each new
dataset carries three things that make the result auditable:

* ``content_hash`` - SHA-256 over schema and values, so two runs that produce the
  same data produce the same identifier;
* ``origins`` - for every output row, which source rows it came from and through
  which transformations, so a cell can be traced back;
* ``lineage_node_id`` - the node in the lineage graph that represents this state.

The operation set is a closed registry (``filter``, ``with_column``, ``group_by``,
``sort_by``, ``head``, ``select``, ``join``) described by JSON parameters, which is
what makes a pipeline replayable: replay reads the parameters, not the objects.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from omni.core.codes import keeps_leading_zeros
from omni.core.exceptions import OmniError, OmniValueError
from omni.core.ids import canonical_json, sha256_file
from omni.provenance.models import (
    Actor,
    ActorKind,
    Confidence,
    ConfidenceBasis,
    LineLocation,
    Location,
    Method,
    MethodRecord,
    Provenance,
    RowLocation,
    SourceKind,
    SourceRef,
)

#: Every arithmetic operator is binary.
BINARY_OPERATOR_ARITY: Final[int] = 2

FILTER_OPS: Final[dict[str, Any]] = {
    "eq": pc.equal,
    "ne": pc.not_equal,
    "gt": pc.greater,
    "ge": pc.greater_equal,
    "lt": pc.less,
    "le": pc.less_equal,
}

ARITHMETIC_OPS: Final[dict[str, Any]] = {
    "add": pc.add,
    "sub": pc.subtract,
    "mul": pc.multiply,
    "div": pc.divide,
}


@dataclass(frozen=True, slots=True)
class SourceCell:
    """A row of a source that contributed to an output row."""

    source_id: str
    line: int
    sheet: str | None = None


@dataclass(frozen=True, slots=True)
class RowOrigin:
    """Where one output row came from."""

    cells: tuple[SourceCell, ...]
    method: Method
    transformation_ids: tuple[str, ...] = ()

    def merged(self, other: RowOrigin, method: Method, op_id: str) -> RowOrigin:
        """Combine two origins (used by join and group_by)."""
        return RowOrigin(
            cells=self.cells + other.cells,
            method=method,
            transformation_ids=self.transformation_ids + other.transformation_ids + (op_id,),
        )


@dataclass(frozen=True, slots=True)
class OpContext:
    """The identity of the operation being applied."""

    op_id: str
    method: Method
    params: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class DatasetSchema:
    """Column names and Arrow types of a dataset."""

    fields: tuple[tuple[str, str], ...]

    @classmethod
    def of(cls, table: pa.Table) -> DatasetSchema:
        """Build the schema description from an Arrow table."""
        return cls(tuple((field.name, str(field.type)) for field in table.schema))

    def to_dict(self) -> dict[str, str]:
        """Mapping of column name to Arrow type."""
        return dict(self.fields)


def hash_table(table: pa.Table) -> str:
    """Return a deterministic SHA-256 over the schema and every value.

    Row order and values both matter: sorting the same rows differently is a
    different dataset, and the hash says so.
    """
    digest = hashlib.sha256()
    for field_ in table.schema:
        digest.update(field_.name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(str(field_.type).encode("utf-8"))
        digest.update(b"\x01")
    for column in table.columns:
        for chunk in column.chunks:
            for value in chunk.to_pylist():
                digest.update(canonical_json(value))
                digest.update(b"\x02")
    return digest.hexdigest()


def _column_index(table: pa.Table, name: str) -> int:
    """Return the index of ``name`` or raise a typed error."""
    index = int(table.schema.get_field_index(name))
    if index < 0:
        raise OmniError("column does not exist", code="OMNI-DATA-001", context={"column": name})
    return index


def _require_column(table: pa.Table, name: str) -> None:
    if name not in table.column_names:
        raise OmniError(
            "column does not exist",
            code="OMNI-DATA-001",
            context={"column": name, "available": table.column_names},
        )


def _try_cast(values: list[str | None], target: pa.DataType, parser: Any) -> pa.Array | None:
    """Cast every non-null value with ``parser``; return None if any value fails."""
    parsed: list[Any] = []
    for value in values:
        if value is None or value == "":
            parsed.append(None)
            continue
        try:
            parsed.append(parser(value))
        except (ValueError, ArithmeticError, InvalidOperation):
            return None
    return pa.array(parsed, type=target)


def _infer_column(array: pa.ChunkedArray) -> pa.ChunkedArray:
    """Infer a column type without ever producing a binary float.

    Order matters: integer, then exact decimal, then date, then text. A money
    column that would have been read as ``double`` by a naive CSV reader becomes
    ``decimal128(38, 4)`` instead, which is the whole point.
    """
    values = array.cast(pa.string()).to_pylist()
    if all(value is None or value == "" for value in values):
        return array.cast(pa.string())
    if keeps_leading_zeros(values):
        # An account code, not a number: ``0010`` and ``10`` are different accounts.
        return array.cast(pa.string())
    candidates = (
        (pa.int64(), int),
        (pa.decimal128(18, 4), lambda value: Decimal(value.strip())),
        (pa.date32(), lambda value: date.fromisoformat(value.strip())),
    )
    for target, parser in candidates:
        try:
            cast = _try_cast(values, target, parser)
        except (pa.ArrowInvalid, pa.ArrowNotImplementedError):
            continue
        if cast is not None:
            return pa.chunked_array([cast])
    return array.cast(pa.string())


def _infer_table(table: pa.Table) -> pa.Table:
    """Infer every column of a string-only table."""
    columns = [_infer_column(table[name]) for name in table.column_names]
    return pa.Table.from_arrays(columns, names=table.column_names)


def _eval_expr(table: pa.Table, expr: Mapping[str, Any]) -> pa.ChunkedArray:
    """Evaluate an arithmetic expression exactly, with :class:`Decimal`.

    The evaluation is row-wise and uses Python ``Decimal`` rather than Arrow's
    decimal kernels: Arrow widens the result type on every multiply and rejects
    the cast back, and any float shortcut would silently lose a piastre. Speed
    comes later (Phase 7 moves this to a Rust kernel with the same semantics);
    correctness comes now.
    """
    columns = {name: table[name].to_pylist() for name in table.column_names}

    def evaluate(  # noqa: PLR0911, PLR0912 - one branch and return per node kind
        node: Mapping[str, Any], row: int
    ) -> Decimal | None:
        if "col" in node:
            name = str(node["col"])
            if name not in columns:
                raise OmniError(
                    "column does not exist",
                    code="OMNI-DATA-001",
                    context={"column": name, "available": table.column_names},
                )
            value = columns[name][row]
            if value is None:
                return None
            if isinstance(value, Decimal):
                return value
            if isinstance(value, int):
                return Decimal(value)
            raise OmniValueError(
                "arithmetic requires integer or decimal columns",
                code="OMNI-DATA-002",
                context={"column": name, "type": type(value).__name__},
            )
        if "const" in node:
            return Decimal(str(node["const"]))
        operator = str(node.get("op", ""))
        args = node.get("args", [])
        if operator not in ARITHMETIC_OPS:
            raise OmniValueError(
                f"unknown arithmetic operator {operator!r}",
                code="OMNI-DATA-002",
                context={"operator": operator, "allowed": sorted(ARITHMETIC_OPS)},
            )
        if len(args) != BINARY_OPERATOR_ARITY:
            raise OmniValueError(
                f"operator {operator!r} takes exactly two arguments",
                code="OMNI-DATA-002",
                context={"operator": operator, "count": len(args)},
            )
        left = evaluate(args[0], row)
        right = evaluate(args[1], row)
        if left is None or right is None:
            return None
        if operator == "add":
            return left + right
        if operator == "sub":
            return left - right
        if operator == "mul":
            return left * right
        if right == 0:
            raise OmniValueError(
                "division by zero",
                code="OMNI-DATA-002",
                context={"row": row},
            )
        return (left / right).quantize(Decimal("0.00000001"))

    values = [evaluate(expr, row) for row in range(table.num_rows)]
    return pa.chunked_array([pa.array(values, type=pa.decimal128(38, 4))])


def _apply_filter(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    column = str(params["column"])
    operator = str(params["operator"])
    _require_column(table, column)
    if operator not in FILTER_OPS:
        raise OmniValueError(
            f"unknown filter operator {operator!r}",
            code="OMNI-DATA-002",
            context={"operator": operator, "allowed": sorted(FILTER_OPS)},
        )
    scalar = pa.scalar(params["value"], type=table[column].type)
    mask = FILTER_OPS[operator](table[column], scalar)
    return table.filter(pc.fill_null(mask, False))


def _apply_with_column(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    name = str(params["name"])
    if name in table.column_names:
        raise OmniError(
            "column already exists; rename it before adding",
            code="OMNI-DATA-011",
            context={"column": name},
        )
    values = _eval_expr(table, params["expr"])
    return table.append_column(name, values)


def _apply_group_by(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    keys = [str(key) for key in params["keys"]]
    measures = dict(params["measures"])
    for key in keys:
        _require_column(table, key)
    for source_column in measures.values():
        _require_column(table, str(source_column))
    aggregations = [(str(source), "sum") for source in measures.values()]
    grouped = table.group_by(keys).aggregate(aggregations)
    names = [*keys, *[f"{source}_sum" for source in measures.values()]]
    grouped = grouped.select(names)
    rename = {f"{source}_sum": target for target, source in measures.items()}
    for old, new in rename.items():
        grouped = grouped.rename_columns(
            [new if column == old else column for column in grouped.column_names]
        )
    return grouped


def _apply_sort_by(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    keys = [
        (str(item["column"]), "descending" if item.get("descending") else "ascending")
        for item in params["keys"]
    ]
    for column, _ in keys:
        _require_column(table, column)
    return table.sort_by(keys)


def _apply_head(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    return table.slice(0, int(params["n"]))


def _apply_select(table: pa.Table, params: Mapping[str, Any]) -> pa.Table:
    columns = [str(column) for column in params["columns"]]
    for column in columns:
        _require_column(table, column)
    return table.select(columns)


def _apply_join(table: pa.Table, params: Mapping[str, Any], other: pa.Table | None) -> pa.Table:
    if other is None:
        raise OmniValueError(
            "join requires a second dataset",
            code="OMNI-DATA-002",
            context={"keys": params["on"]},
        )
    keys = [str(key) for key in params["on"]]
    return table.join(other, keys=keys, join_type=str(params.get("how", "inner")))


OPERATIONS: Final[dict[str, Any]] = {
    "filter": _apply_filter,
    "with_column": _apply_with_column,
    "group_by": _apply_group_by,
    "sort_by": _apply_sort_by,
    "head": _apply_head,
    "select": _apply_select,
}


@dataclass(frozen=True, slots=True)
class Dataset:
    """An immutable table with its origins, sources and lineage node."""

    table: pa.Table
    dataset_id: str
    lineage_node_id: str
    origins: tuple[RowOrigin, ...]
    sources: Mapping[str, SourceRef]
    transformations: tuple[str, ...] = ()
    label: str = "dataset"

    # ---- construction -------------------------------------------------
    @classmethod
    def from_table(
        cls,
        table: pa.Table,
        *,
        sources: Mapping[str, SourceRef],
        origins: Sequence[RowOrigin],
        lineage_node_id: str,
        label: str = "dataset",
    ) -> Dataset:
        """Build a dataset, checking that origins line up with rows."""
        if len(origins) != table.num_rows:
            raise OmniValueError(
                "every row needs an origin",
                code="OMNI-DATA-003",
                context={"rows": table.num_rows, "origins": len(origins)},
            )
        digest = hash_table(table)
        return cls(
            table=table,
            dataset_id=f"dataset:{digest[:32]}",
            lineage_node_id=lineage_node_id,
            origins=tuple(origins),
            sources=dict(sources),
            label=label,
        )

    # ---- properties ---------------------------------------------------
    @property
    def content_hash(self) -> str:
        """SHA-256 of schema and values."""
        return hash_table(self.table)

    @property
    def num_rows(self) -> int:
        """Row count."""
        return int(self.table.num_rows)

    @property
    def num_columns(self) -> int:
        """Column count."""
        return int(self.table.num_columns)

    @property
    def column_names(self) -> list[str]:
        """Column names in order."""
        return list(self.table.column_names)

    @property
    def schema(self) -> DatasetSchema:
        """Column names and Arrow types."""
        return DatasetSchema.of(self.table)

    # ---- operations ---------------------------------------------------
    def apply(
        self,
        name: str,
        params: Mapping[str, Any],
        ctx: OpContext,
        *,
        other: Dataset | None = None,
        lineage_node_id: str | None = None,
    ) -> Dataset:
        """Apply one registered operation and return a new dataset."""
        if name not in OPERATIONS and name != "join":
            raise OmniError(
                "unknown operation",
                code="OMNI-DATA-007",
                context={"operation": name, "known": sorted([*OPERATIONS, "join"])},
            )
        effective = OpContext(op_id=ctx.op_id, method=ctx.method, params=params)
        if name == "join":
            if other is None:
                raise OmniError(
                    "join requires another dataset",
                    code="OMNI-DATA-002",
                    context={"operation": name},
                )
            table = _apply_join(self.table, params, other.table)
            origins = self._join_origins(other, effective)
            sources = {**self.sources, **other.sources}
        else:
            table = OPERATIONS[name](self.table, params)
            origins = self._transform_origins(name, effective)
            sources = dict(self.sources)
        return Dataset.from_table(
            table,
            sources=sources,
            origins=origins,
            lineage_node_id=lineage_node_id or self.lineage_node_id,
            label=f"{self.label} -> {name}",
        )

    def _transform_origins(  # noqa: PLR0911 - one return per operation, by design
        self, name: str, ctx: OpContext
    ) -> tuple[RowOrigin, ...]:
        if name in {"filter", "head", "select", "with_column"}:
            if name == "filter":
                return self._origins_for_filter(ctx)
            if name == "head":
                return self.origins[: int(ctx.params["n"])]
            if name == "with_column":
                return tuple(
                    RowOrigin(
                        cells=origin.cells,
                        method=Method.COMPUTATION,
                        transformation_ids=(*origin.transformation_ids, ctx.op_id),
                    )
                    for origin in self.origins
                )
            return self.origins
        if name == "sort_by":
            return self._origins_for_sort(ctx)
        if name == "group_by":
            return self._origins_for_group(ctx)
        return self.origins

    def _origins_for_filter(self, ctx: OpContext) -> tuple[RowOrigin, ...]:
        # Recompute the mask over the same table to map surviving rows back.
        column = str(ctx.params["column"])
        operator = str(ctx.params["operator"])
        scalar = pa.scalar(ctx.params["value"], type=self.table[column].type)
        result = FILTER_OPS[operator](self.table[column], scalar)
        survivors = [index for index, keep in enumerate(result.to_pylist()) if keep is True]
        return tuple(self.origins[index] for index in survivors)

    def _origins_for_sort(self, ctx: OpContext) -> tuple[RowOrigin, ...]:
        order = pc.sort_indices(
            self.table,
            sort_keys=[
                (str(item["column"]), "descending" if item.get("descending") else "ascending")
                for item in ctx.params["keys"]
            ],
        )
        return tuple(self.origins[int(index)] for index in order.to_pylist())

    def _origins_for_group(self, ctx: OpContext) -> tuple[RowOrigin, ...]:
        keys = [str(key) for key in ctx.params["keys"]]
        grouped = _apply_group_by(self.table, ctx.params)
        key_columns = [self.table[key].to_pylist() for key in keys]
        mapping: dict[tuple[Any, ...], list[int]] = {}
        for index in range(self.table.num_rows):
            signature = tuple(column[index] for column in key_columns)
            mapping.setdefault(signature, []).append(index)
        origins: list[RowOrigin] = []
        key_values = [grouped[key].to_pylist() for key in keys]
        for row in range(grouped.num_rows):
            signature = tuple(column[row] for column in key_values)
            members = mapping.get(signature, [])
            cells = tuple(cell for index in members for cell in self.origins[index].cells)
            origins.append(
                RowOrigin(
                    cells=cells,
                    method=Method.AGGREGATION,
                    transformation_ids=(ctx.op_id,),
                )
            )
        return tuple(origins)

    def _join_origins(self, other: Dataset, ctx: OpContext) -> tuple[RowOrigin, ...]:
        keys = [str(key) for key in ctx.params["on"]]
        left_keys = [self.table[key].to_pylist() for key in keys]
        right_keys = [other.table[key].to_pylist() for key in keys]
        right_index: dict[tuple[Any, ...], list[int]] = {}
        for index in range(other.num_rows):
            right_index.setdefault(tuple(column[index] for column in right_keys), []).append(index)
        origins: list[RowOrigin] = []
        for index in range(self.table.num_rows):
            signature = tuple(column[index] for column in left_keys)
            matches = right_index.get(signature, [])
            cells = list(self.origins[index].cells)
            for match in matches:
                cells.extend(other.origins[match].cells)
            origins.append(
                RowOrigin(
                    cells=tuple(cells),
                    method=Method.JOIN,
                    transformation_ids=(ctx.op_id,),
                )
            )
        return tuple(origins)

    # ---- provenance ---------------------------------------------------
    def provenance_for(
        self,
        row: int,
        column: str,
        *,
        actor: Actor | None = None,
        created_at: datetime | None = None,
    ) -> Provenance:
        """Return the provenance record for one cell of this dataset."""
        if not 0 <= row < self.num_rows:
            raise OmniValueError(
                "row index out of range",
                code="OMNI-DATA-008",
                context={"row": row, "rows": self.num_rows},
            )
        _require_column(self.table, column)
        origin = self.origins[row]
        used_sources = {
            cell.source_id: self.sources[cell.source_id]
            for cell in origin.cells
            if cell.source_id in self.sources
        }
        if not used_sources:
            raise OmniError(
                "cell has no resolvable source",
                code="OMNI-DATA-009",
                context={"row": row, "column": column},
            )
        primary = next(iter(used_sources.values()))
        location: Location
        if origin.method is Method.DIRECT_READ and origin.cells:
            location = LineLocation(line=origin.cells[0].line, column=None)
        else:
            location = RowLocation(dataset_id=self.dataset_id, row_index=row, column=column)
        confidence = Confidence(
            score=1.0,
            basis=ConfidenceBasis.DETERMINISTIC_RULE
            if origin.method is not Method.DIRECT_READ
            else ConfidenceBasis.CHECKSUM_VERIFIED,
        )
        return Provenance(
            value_id=f"value:{self.content_hash[:12]}:{row}:{column}",
            sources=list(used_sources.values()) or [primary],
            location=location,
            method=MethodRecord(
                name=origin.method,
                tool="omni.dataset",
                tool_version="0.1.0",
                parameters={"column": column},
            ),
            confidence=confidence,
            lineage_node_id=self.lineage_node_id,
            transformation_ids=list(origin.transformation_ids),
            actor=actor or Actor(kind=ActorKind.SYSTEM, actor_id="engine"),
            created_at=created_at or datetime.now(UTC),
        )

    def to_dict(self) -> dict[str, Any]:
        """A JSON-friendly summary of this dataset."""
        return {
            "dataset_id": self.dataset_id,
            "content_hash": self.content_hash,
            "lineage_node_id": self.lineage_node_id,
            "rows": self.num_rows,
            "columns": self.column_names,
            "schema": self.schema.to_dict(),
        }


def load_csv(
    path: str | Path,
    *,
    source_id: str | None = None,
    lineage_node_id: str = "node:source",
    parse_options: Mapping[str, Any] | None = None,
) -> Dataset:
    """Load a CSV file into an immutable dataset, recording its digest.

    The file is read once and hashed before and after the read: if the bytes
    change while reading, the load fails instead of producing a mixed dataset.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise OmniError(
            "cannot read the file",
            code="OMNI-IO-001",
            context={"path": str(file_path)},
        )
    before = sha256_file(file_path)
    try:
        delimiter = str((parse_options or {}).get("delimiter", ","))
        try:
            with file_path.open(encoding="utf-8", newline="") as handle:
                header = next(csv.reader(handle, delimiter=delimiter), None)
        except csv.Error as exc:
            raise OmniError(
                "cannot parse the file",
                code="OMNI-PARSE-001",
                context={"path": str(file_path), "detail": str(exc)},
            ) from exc
        if not header:
            raise OmniError(
                "cannot parse the file",
                code="OMNI-PARSE-001",
                context={"path": str(file_path), "detail": "the file has no header row"},
            )
        repeated = sorted(name for name, times in Counter(header).items() if times > 1)
        if repeated:
            raise OmniError(
                "cannot parse the file",
                code="OMNI-PARSE-001",
                context={
                    "path": str(file_path),
                    "detail": "duplicate column names: " + ", ".join(repeated[:5]),
                },
            )
        table = pacsv.read_csv(
            file_path,
            read_options=pacsv.ReadOptions(encoding="utf-8"),
            parse_options=pacsv.ParseOptions(
                delimiter=str((parse_options or {}).get("delimiter", ",")),
                newlines_in_values=False,
            ),
            convert_options=pacsv.ConvertOptions(
                column_types={name: pa.string() for name in header},
                strings_can_be_null=True,
                include_columns=None,
            ),
        )
        table = _infer_table(table)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError, UnicodeDecodeError) as exc:
        raise OmniError(
            "cannot parse the file",
            code="OMNI-PARSE-001",
            context={"path": str(file_path), "detail": str(exc)},
        ) from exc
    after = sha256_file(file_path)
    if before != after:
        raise OmniError(
            "the file changed after reading",
            code="OMNI-IO-002",
            context={"path": str(file_path), "before": before.sha256, "after": after.sha256},
        )
    identifier = source_id or f"src-{file_path.stem}"
    source = SourceRef(
        source_id=identifier,
        kind=SourceKind.FILE,
        uri=file_path.resolve().as_uri(),
        sha256=after.sha256,
        size_bytes=after.size_bytes,
        mime_type="text/csv",
        captured_at=datetime.now(UTC),
    )
    origins = tuple(
        RowOrigin(
            cells=(SourceCell(source_id=identifier, line=index + 2),), method=Method.DIRECT_READ
        )
        for index in range(table.num_rows)
    )
    return Dataset.from_table(
        table,
        sources={identifier: source},
        origins=origins,
        lineage_node_id=lineage_node_id,
        label=file_path.name,
    )
