"""Data structures of the ingestion layer.

Every structure here is immutable (frozen dataclass) and serialisable to plain
JSON, because the ingest report is written to the audit trail and shown in the
UI. A cell reference is kept as ``(sheet, row, column)`` with zero-based indices
so a value can be traced back to the exact cell it came from.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import pyarrow as pa


class SourceFormat(StrEnum):
    """The container format of an ingested file."""

    XLSX = "xlsx"
    XLSM = "xlsm"
    XLSB = "xlsb"
    XLS = "xls"
    ODS = "ods"
    CSV = "csv"
    TSV = "tsv"
    UNKNOWN = "unknown"


class ColumnKind(StrEnum):
    """Inferred logical type of a column."""

    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"
    DATETIME = "datetime"
    BOOLEAN = "boolean"
    TEXT = "text"
    EMPTY = "empty"


@dataclass(frozen=True, slots=True)
class CellRef:
    """Where one value came from."""

    source_id: str
    sheet: str
    row: int
    column: int

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "source_id": self.source_id,
            "sheet": self.sheet,
            "row": self.row,
            "column": self.column,
        }


@dataclass(frozen=True, slots=True)
class SheetInfo:
    """What we know about one sheet without reading all of it."""

    name: str
    index: int
    visible: bool
    rows: int | None = None
    columns: int | None = None
    merged_ranges: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "name": self.name,
            "index": self.index,
            "visible": self.visible,
            # A sheet's own count includes its header row: a five-row file plus a
            # header is six physical rows. It was reported as "rows", so the CLI
            # said 6 for a file of 5 data rows. The data rows are the tables'.
            "physical_rows": self.rows,
            "columns": self.columns,
            "merged_ranges": list(self.merged_ranges),
        }


@dataclass(frozen=True, slots=True)
class ColumnProfile:
    """Inferred type of one column with the evidence behind it."""

    name: str
    kind: ColumnKind
    confidence: float
    sampled: int
    matched: int
    locale: str
    examples: tuple[str, ...] = ()
    #: The kind the sample pointed at, when reading every value showed it was too
    #: narrow. A column sampled as integers that holds 1000.50 is widened to
    #: decimal, and this records why so the report can say it instead of the value
    #: disappearing into an integer.
    widened_from: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        payload: dict[str, Any] = {
            "name": self.name,
            "kind": self.kind.value,
            "confidence": round(self.confidence, 4),
            "sampled": self.sampled,
            "matched": self.matched,
            "locale": self.locale,
            "examples": list(self.examples),
        }
        if self.widened_from:
            payload["widened_from"] = self.widened_from
        return payload


@dataclass(frozen=True, slots=True)
class FormulaAudit:
    """A formula cell whose cached value we could compare with a recomputation."""

    sheet: str
    row: int
    column: int
    formula: str
    cached: Any
    recomputed: Any
    agrees: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "sheet": self.sheet,
            "row": self.row,
            "column": self.column,
            "formula": self.formula,
            "cached": self.cached,
            "recomputed": self.recomputed,
            "agrees": self.agrees,
        }


@dataclass(frozen=True, slots=True)
class HiddenContentReport:
    """Hidden sheets, rows and columns, plus anything the user could not see."""

    hidden_sheets: tuple[str, ...] = ()
    very_hidden_sheets: tuple[str, ...] = ()
    hidden_rows: int = 0
    hidden_columns: int = 0
    defined_names: tuple[str, ...] = ()

    @property
    def has_hidden_content(self) -> bool:
        """True when anything was hidden from the reader of the workbook."""
        return bool(
            self.hidden_sheets or self.very_hidden_sheets or self.hidden_rows or self.hidden_columns
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "hidden_sheets": list(self.hidden_sheets),
            "very_hidden_sheets": list(self.very_hidden_sheets),
            "hidden_rows": self.hidden_rows,
            "hidden_columns": self.hidden_columns,
            "defined_names": list(self.defined_names),
        }


@dataclass(frozen=True, slots=True)
class MacroReport:
    """Presence of macros. They are reported and hashed, never executed."""

    present: bool = False
    parts: tuple[str, ...] = ()
    payload_sha256: tuple[str, ...] = ()
    executed: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "present": self.present,
            "parts": list(self.parts),
            "payload_sha256": list(self.payload_sha256),
            "executed": self.executed,
        }


@dataclass(frozen=True, slots=True)
class ProtectionReport:
    """Whether the file is password protected and how ingestion handled it."""

    encrypted: bool = False
    unlocked: bool = False
    method: str = "none"
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "encrypted": self.encrypted,
            "unlocked": self.unlocked,
            "method": self.method,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class IngestReport:
    """Everything the ingestion learned that is not the data itself."""

    source_path: str
    source_sha256: str
    source_bytes: int
    source_format: SourceFormat
    encoding: str | None
    sheets: tuple[SheetInfo, ...] = ()
    hidden: HiddenContentReport = field(default_factory=HiddenContentReport)
    macros: MacroReport = field(default_factory=MacroReport)
    protection: ProtectionReport = field(default_factory=ProtectionReport)
    external_links: tuple[str, ...] = ()
    formulas: tuple[FormulaAudit, ...] = ()
    hardcoded_suspects: tuple[CellRef, ...] = ()
    issues: tuple[dict[str, Any], ...] = ()
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the audit trail and the CLI."""
        return {
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "source_bytes": self.source_bytes,
            "source_format": self.source_format.value,
            "encoding": self.encoding,
            "sheets": [sheet.to_dict() for sheet in self.sheets],
            "hidden": self.hidden.to_dict(),
            "macros": self.macros.to_dict(),
            "protection": self.protection.to_dict(),
            "external_links": list(self.external_links),
            "formulas": [audit.to_dict() for audit in self.formulas],
            "hardcoded_suspects": [ref.to_dict() for ref in self.hardcoded_suspects],
            "issues": list(self.issues),
            "duration_seconds": round(self.duration_seconds, 3),
        }


@dataclass(frozen=True, slots=True)
class IngestedTable:
    """One detected table, as an Arrow table plus its provenance anchors."""

    name: str
    sheet: str
    table: pa.Table
    profiles: tuple[ColumnProfile, ...]
    header_row: int
    first_data_row: int
    first_column: int
    source_id: str

    @property
    def rows(self) -> int:
        """Number of data rows."""
        return int(self.table.num_rows)

    def cell_ref(self, row_index: int, column_index: int) -> CellRef:
        """Trace one output cell back to the sheet cell it came from."""
        return CellRef(
            source_id=self.source_id,
            sheet=self.sheet,
            row=self.first_data_row + row_index,
            column=self.first_column + column_index,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise the shape and profiles, without the rows."""
        return {
            "name": self.name,
            "sheet": self.sheet,
            "rows": self.table.num_rows,
            "columns": [profile.to_dict() for profile in self.profiles],
            "header_row": self.header_row,
            "first_data_row": self.first_data_row,
            "first_column": self.first_column,
            "source_id": self.source_id,
        }


@dataclass(frozen=True, slots=True)
class IngestResult:
    """The complete outcome of ingesting one file."""

    report: IngestReport
    tables: tuple[IngestedTable, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialise the report and the table shapes."""
        return {
            "report": self.report.to_dict(),
            "tables": [table.to_dict() for table in self.tables],
        }
