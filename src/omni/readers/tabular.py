"""Parquet and Avro readers with a schema fingerprint for drift tests.

Batches are streamed: a file is never materialised as one list unless the
caller asks for it with an explicit limit.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import fastavro
import pyarrow as pa
import pyarrow.parquet as pq

from omni.readers.ooxml import ReaderError

DEFAULT_BATCH = 50_000


@dataclass(slots=True)
class Column:
    """One column of a table schema."""

    name: str
    type: str
    nullable: bool = True
    logical: str | None = None


@dataclass(slots=True)
class Schema:
    """A column list with a stable fingerprint."""

    columns: list[Column]
    source: str = ""

    def names(self) -> list[str]:
        """Names."""
        return [column.name for column in self.columns]

    def fingerprint(self) -> str:
        """Fingerprint."""
        payload = [
            {"name": c.name, "type": c.type, "nullable": c.nullable, "logical": c.logical}
            for c in self.columns
        ]
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class Drift:
    """One difference between two schemas."""

    kind: str
    column: str
    before: str | None = None
    after: str | None = None


def compare(before: Schema, after: Schema) -> list[Drift]:
    """Differences that would break a consumer reading the newer file."""
    drifts: list[Drift] = []
    old = {column.name: column for column in before.columns}
    new = {column.name: column for column in after.columns}
    for name, column in old.items():
        if name not in new:
            drifts.append(Drift("removed", name, column.type, None))
            continue
        fresh = new[name]
        if fresh.type != column.type:
            drifts.append(Drift("type_changed", name, column.type, fresh.type))
        if fresh.nullable != column.nullable:
            drifts.append(
                Drift("nullability_changed", name, str(column.nullable), str(fresh.nullable))
            )
    for name, column in new.items():
        if name not in old:
            drifts.append(Drift("added", name, None, column.type))
    return drifts


def _arrow_column(field_: pa.Field) -> Column:
    """Arrow column."""
    kind = str(field_.type)
    logical = None
    if pa.types.is_decimal(field_.type):
        logical = f"decimal({field_.type.precision},{field_.type.scale})"
    elif pa.types.is_date(field_.type):
        logical = "date"
    elif pa.types.is_timestamp(field_.type):
        logical = "timestamp"
    return Column(name=field_.name, type=kind, nullable=field_.nullable, logical=logical)


def _open_parquet(path: Path) -> pq.ParquetFile:
    """Open a Parquet file, turning anything the library raises into a ReaderError."""
    if not path.exists():
        raise ReaderError(
            "the Parquet file does not exist", code="OMNI-RDR-060", context={"path": str(path)}
        )
    try:
        return pq.ParquetFile(path)
    except Exception as exc:  # a broken file is reported, not raised raw
        raise ReaderError(
            "the Parquet file could not be opened",
            code="OMNI-RDR-061",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc


def parquet_schema(path: Path) -> Schema:
    """Parquet schema."""
    handle = _open_parquet(path)
    try:
        columns = [_arrow_column(f) for f in handle.schema_arrow]
    except Exception as exc:  # a corrupt footer is reported, not raised raw
        raise ReaderError(
            "the Parquet schema could not be read",
            code="OMNI-RDR-065",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc
    return Schema(columns=columns, source=str(path))


def parquet_row_count(path: Path) -> int:
    """Parquet row count."""
    handle = _open_parquet(path)
    try:
        return int(handle.metadata.num_rows)
    except Exception as exc:  # a footer that lies about its rows is reported
        raise ReaderError(
            "the Parquet row count could not be read",
            code="OMNI-RDR-063",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc


def iter_parquet(path: Path, batch_size: int = DEFAULT_BATCH) -> Iterator[pa.RecordBatch]:
    """Iter parquet."""
    if batch_size < 1:
        raise ReaderError(
            "the batch size must be at least one",
            code="OMNI-RDR-062",
            context={"batch_size": batch_size},
        )
    handle = _open_parquet(path)
    try:
        yield from handle.iter_batches(batch_size=batch_size)
    except Exception as exc:  # a page that will not decompress is reported
        raise ReaderError(
            "the Parquet data could not be read",
            code="OMNI-RDR-064",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc


def read_parquet(path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Read parquet."""
    rows: list[dict[str, Any]] = []
    for batch in iter_parquet(path):
        rows.extend(batch.to_pylist())
        if limit is not None and len(rows) >= limit:
            return rows[:limit]
    return rows


# ---------------------------------------------------------------------------- Avro


def _avro_type(spec: Any) -> tuple[str, str | None]:
    """Avro type."""
    if isinstance(spec, str):
        return spec, None
    if isinstance(spec, list):
        non_null = [item for item in spec if item != "null"]
        kind, logical = _avro_type(non_null[0]) if non_null else ("null", None)
        return kind, logical
    if isinstance(spec, dict):
        kind = _avro_type(spec.get("type", "unknown"))[0]
        logical = spec.get("logicalType")
        if logical == "decimal":
            return kind, f"decimal({spec.get('precision')},{spec.get('scale')})"
        return kind, logical
    return str(spec), None


def avro_schema(path: Path) -> Schema:
    """Avro schema."""
    if not path.exists():
        raise ReaderError(
            "the Avro file does not exist", code="OMNI-RDR-063", context={"path": str(path)}
        )
    try:
        with path.open("rb") as handle:
            reader = fastavro.reader(handle)
            writer_schema = cast("dict[str, Any]", reader.writer_schema)
    except Exception as exc:  # a broken file is reported, not raised raw
        raise ReaderError(
            "the Avro file could not be opened",
            code="OMNI-RDR-064",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc
    columns: list[Column] = []
    for field_ in writer_schema.get("fields", []):
        spec = field_.get("type")
        kind, logical = _avro_type(spec)
        nullable = isinstance(spec, list) and "null" in spec
        columns.append(
            Column(name=str(field_["name"]), type=kind, nullable=nullable, logical=logical)
        )
    return Schema(columns=columns, source=str(path))


def _stream_guard(label: str, code: str, path: Path, source: Iterator[Any]) -> Iterator[Any]:
    """Stream a reader's rows, and turn a broken file into a refusal with a code.

    Avro reports a damaged file while the records are being pulled, not when the
    handle is opened, so the guard has to sit around the iteration itself. The
    code is OMNI-RDR-066: 060 to 065 are already taken by the Parquet and Avro
    paths above.
    """
    try:
        yield from source
    except ReaderError:
        raise
    except Exception as exc:  # a broken file is reported, not raised raw
        raise ReaderError(
            f"the {label} file could not be read",
            code=code,
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc


def _iter_avro_raw(path: Path) -> Iterator[dict[str, Any]]:
    """Iter avro."""
    with path.open("rb") as handle:
        for record in fastavro.reader(handle):
            row = cast("dict[Any, Any]", record)
            yield {str(key): value for key, value in row.items()}


def iter_avro(path: Path) -> Iterator[dict[str, Any]]:
    """Iter avro, refusing a damaged file with a code."""
    return _stream_guard("Avro", "OMNI-RDR-066", Path(path), _iter_avro_raw(path))


def read_avro(path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Read avro."""
    rows: list[dict[str, Any]] = []
    for record in iter_avro(path):
        rows.append(record)
        if limit is not None and len(rows) >= limit:
            break
    return rows
