"""Streaming ingestion of large text files into an Arrow IPC file.

``read_text_sheet`` is fine for a sheet; it is not fine for a 10-million-row CSV,
which would become ten million Python lists. This module streams: it reads a
sample to detect the encoding, the delimiter and the column types, then converts
batch by batch, writes each batch to an Arrow IPC stream on disk, and holds at
most one batch in memory. Every batch is accounted for by a memory budget, and a
batch that does not fit is spilled and appended from disk.
"""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa
from pyarrow import ipc

from omni.core.exceptions import OmniError
from omni.ingest.encoding import detect_encoding
from omni.ingest.infer import build_column, infer_column
from omni.ingest.locale import LocaleProfile, detect_locale
from omni.ingest.models import ColumnProfile
from omni.storage.budget import MemoryBudget, arrow_nbytes

SAMPLE_BYTES = 256 * 1024
SAMPLE_ROWS = 2_000
DEFAULT_BATCH_ROWS = 50_000
CSV_FIELD_LIMIT = 1024 * 1024


class StreamError(OmniError):
    """Raised when a large text file cannot be streamed."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-050", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class StreamResult:
    """What a streaming ingestion measured."""

    rows: int
    columns: int
    seconds: float
    output_bytes: int
    spills: int
    budget_refusals: int
    peak_accounted_bytes: int
    encoding: str
    delimiter: str
    profiles: tuple[ColumnProfile, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the CLI and the report."""
        return {
            "rows": self.rows,
            "columns": self.columns,
            "seconds": round(self.seconds, 3),
            "rows_per_second": int(self.rows / self.seconds) if self.seconds else 0,
            "output_bytes": self.output_bytes,
            "spills": self.spills,
            "budget_refusals": self.budget_refusals,
            "peak_accounted_bytes": self.peak_accounted_bytes,
            "encoding": self.encoding,
            "delimiter": self.delimiter,
            "profiles": [profile.to_dict() for profile in self.profiles],
        }


def _sniff_delimiter(sample: str) -> str:
    lines = [line for line in sample.splitlines() if line.strip()][:30]
    if not lines:
        return ","
    best = (",", 0)
    for delimiter in (",", ";", "\t", "|"):
        counts = [line.count(delimiter) for line in lines]
        if not counts or max(counts) == 0:
            continue
        score = counts[0] * 10 + len(lines) if len(set(counts)) == 1 else sum(counts) // len(counts)
        if score > best[1]:
            best = (delimiter, score)
    return best[0]


def stream_text_to_arrow(
    source: Path,
    target: Path,
    *,
    budget: MemoryBudget,
    encoding: str | None = None,
    delimiter: str | None = None,
    locale: LocaleProfile | None = None,
    sample_rows: int = SAMPLE_ROWS,
    batch_rows: int = DEFAULT_BATCH_ROWS,
) -> StreamResult:
    """Stream a delimited text file into an Arrow IPC file with bounded memory."""
    started = time.perf_counter()
    source = Path(source)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    csv.field_size_limit(CSV_FIELD_LIMIT)

    with source.open("rb") as binary:
        head = binary.read(SAMPLE_BYTES)
        guess = detect_encoding(head) if encoding is None else None
        used_encoding = encoding or (guess.encoding if guess is not None else "utf-8")
        binary.seek(0)
        text = io.TextIOWrapper(binary, encoding=used_encoding, newline="")
        used_delimiter = delimiter or _sniff_delimiter(text.read(SAMPLE_BYTES))
        text.seek(0)
        reader = csv.reader(text, delimiter=used_delimiter)
        try:
            header_row = next(reader)
        except StopIteration as exc:
            raise StreamError("the text file is empty", code="OMNI-ING-051") from exc
        sample: list[list[str]] = []
        for row in reader:
            sample.append(row)
            if len(sample) >= sample_rows:
                break
        if not sample:
            raise StreamError("the text file has a header but no data rows", code="OMNI-ING-052")
        columns: list[list[Any]] = [[] for _ in header_row]
        for row in sample:
            for index in range(len(header_row)):
                columns[index].append(row[index] if index < len(row) else None)
        used_locale = (
            locale
            or detect_locale(
                [str(value) for column in columns for value in column if value is not None][:2000]
            )[0]
        )
        profiles = [
            infer_column(name or f"column_{index + 1}", column, locale=used_locale)
            for index, (name, column) in enumerate(zip(header_row, columns, strict=True))
        ]
        names = [name or f"column_{index + 1}" for index, name in enumerate(header_row)]

        rows_written = 0
        spills = 0
        pending: list[list[Any]] = []
        writer_handle = target.open("wb")
        writer: Any = None
        try:
            for row in itertools.chain(sample, reader):
                pending.append(list(row))
                if len(pending) < batch_rows:
                    continue
                table = _batch_to_table(pending, names, profiles, used_locale)
                writer, rows_written, spills = _write_batch(
                    writer, table, writer_handle, budget, rows_written, spills
                )
                pending = []
            if pending:
                table = _batch_to_table(pending, names, profiles, used_locale)
                writer, rows_written, spills = _write_batch(
                    writer, table, writer_handle, budget, rows_written, spills
                )
        finally:
            if writer is not None:
                writer.close()
            writer_handle.close()
    elapsed = time.perf_counter() - started
    stats = budget.stats()
    return StreamResult(
        rows=rows_written,
        columns=len(names),
        seconds=elapsed,
        output_bytes=target.stat().st_size,
        spills=spills,
        budget_refusals=stats.refusals,
        peak_accounted_bytes=stats.peak_bytes,
        encoding=used_encoding,
        delimiter=used_delimiter,
        profiles=tuple(profiles),
    )


def _batch_to_table(
    rows: list[list[Any]], names: list[str], profiles: list[ColumnProfile], locale: LocaleProfile
) -> pa.Table:
    columns: list[list[Any]] = [[] for _ in names]
    for row in rows:
        for index in range(len(names)):
            columns[index].append(row[index] if index < len(row) else None)
    arrays = []
    for index, (column, profile) in enumerate(zip(columns, profiles, strict=True)):
        final, array = build_column(column, profile, locale)
        if final.widened_from:
            # The stream's schema was fixed by the first batch, so a column that
            # turns out to hold decimals cannot be widened in place. Refusing is
            # the only honest answer: writing it as integers would cut the value,
            # and the reader would never know.
            raise StreamError(
                "a column sampled as whole numbers holds a decimal value; the streaming "
                "reader cannot widen a column after it has started writing it",
                code="OMNI-ING-053",
                context={"column": names[index], "sampled_as": final.widened_from},
            )
        arrays.append(array)
    return pa.Table.from_arrays(arrays, names=names)


def _write_batch(
    writer: Any,
    table: pa.Table,
    handle: Any,
    budget: MemoryBudget,
    rows_written: int,
    spills: int,
) -> tuple[Any, int, int]:
    """Write one batch, spilling it first when it does not fit the budget."""
    if writer is None:
        writer = ipc.new_stream(handle, table.schema)
    nbytes = arrow_nbytes(table)
    if budget.try_reserve(nbytes, what="batch"):
        try:
            writer.write_table(table)
        finally:
            budget.release(nbytes)
    else:
        spill = budget.spill(table, tag="ingest")
        spills += 1
        try:
            writer.write_table(spill.read())
        finally:
            spill.delete()
    return writer, rows_written + table.num_rows, spills


def file_sha256(path: Path) -> str:
    """Hash a file without loading it."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
