"""The ingestion engine: one file in, typed tables plus a safety report out.

The engine is the only place that decides the order of operations, and the order
is deliberate:

1. hash the source bytes and keep the hash;
2. sniff the container from bytes (never from the extension);
3. deal with encryption before anything tries to parse;
4. collect the safety reports (macros, hidden content, external links);
5. read the sheets, expand merged cells, detect tables and headers;
6. infer types with confidence and build Arrow tables with cell provenance;
7. compare formulas with their cached values;
8. re-hash the source and fail loudly if it changed.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.core.exceptions import OmniError
from omni.ingest.encoding import decode_text
from omni.ingest.formulas import audit_formulas
from omni.ingest.headers import detect_tables, expand_merged
from omni.ingest.infer import infer_table
from omni.ingest.locale import LocaleProfile
from omni.ingest.models import (
    CellRef,
    FormulaAudit,
    HiddenContentReport,
    IngestedTable,
    IngestReport,
    IngestResult,
    ProtectionReport,
    SheetInfo,
    SourceFormat,
)
from omni.ingest.protected import ProtectionError, is_encrypted, unlock
from omni.ingest.readers import RawSheet, read_text_sheet, read_workbook
from omni.ingest.reports import (
    defined_names,
    external_links,
    formula_cells,
    hidden_rows_and_columns,
    hidden_sheets,
    macro_report,
)
from omni.ingest.sniff import sniff

LOW_CONFIDENCE: float = 0.9
MAX_TABLES_PER_FILE: int = 50


class IngestError(OmniError):
    """Raised when a file cannot be ingested safely."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-001", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class IngestOptions:
    """Everything the caller may decide about one ingestion."""

    locale: LocaleProfile | None = None
    encoding: str | None = None
    delimiter: str | None = None
    password: str | None = None
    include_hidden: bool = False
    max_rows_per_sheet: int | None = None
    max_tables: int = MAX_TABLES_PER_FILE
    workdir: Path | None = None
    #: Columns the caller knows hold amounts. Inference only sees a sample of the
    #: cells, and an amount column whose sample is whole numbers would otherwise be
    #: read as integers. Naming the column here keeps it decimal whatever the sample.
    decimal_columns: tuple[str, ...] = ()


def _clean_headers(row: list[Any]) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(row):
        name = "" if value is None else str(value).strip()
        if not name:
            name = f"column_{index + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        names.append(name)
    return names


def _sheet_infos(sheets: list[RawSheet]) -> tuple[SheetInfo, ...]:
    return tuple(
        SheetInfo(
            name=sheet.name,
            index=sheet.index,
            visible=sheet.visible,
            rows=len(sheet.rows),
            columns=max((len(row) for row in sheet.rows), default=0),
            merged_ranges=sheet.merged_ranges,
        )
        for sheet in sheets
    )


def _build_tables(
    sheets: list[RawSheet],
    *,
    source_id: str,
    options: IngestOptions,
) -> list[IngestedTable]:
    tables: list[IngestedTable] = []
    for sheet in sheets:
        if not sheet.visible and not options.include_hidden:
            continue
        rows, _expanded = expand_merged([list(row) for row in sheet.rows], sheet.merged_ranges)
        if not rows:
            continue
        for span_index, span in enumerate(detect_tables(rows)):
            if len(tables) >= options.max_tables:
                break
            header = _clean_headers(rows[span.header_row][: span.last_column + 1])
            data_rows = [
                row[span.first_column : span.last_column + 1]
                for row in rows[span.first_data_row : span.last_data_row + 1]
            ]
            if not data_rows:
                continue
            profiles, table = infer_table(
                header,
                data_rows,
                locale=options.locale,
                force_decimal=options.decimal_columns,
            )
            tables.append(
                IngestedTable(
                    name=f"{sheet.name}[{span_index + 1}]",
                    sheet=sheet.name,
                    table=table,
                    profiles=tuple(profiles),
                    header_row=span.header_row,
                    first_data_row=span.first_data_row,
                    first_column=span.first_column,
                    source_id=f"{source_id}:{sheet.name}:{span_index + 1}",
                )
            )
    return tables


def _issues_for(
    *,
    hidden: HiddenContentReport,
    macros_present: bool,
    links: tuple[str, ...],
    tables: list[IngestedTable],
    protection: ProtectionReport,
    skipped_formulas: int,
    missing_cached: int = 0,
) -> tuple[dict[str, Any], ...]:
    issues: list[dict[str, Any]] = []
    if hidden.has_hidden_content:
        issues.append(
            {
                "code": "OMNI-ING-101",
                "severity": "warning",
                "message_ar": "الملف يحتوي على محتوى مخفي (شيتات أو صفوف أو أعمدة)",
                "message_en": "the file contains hidden content",
                "context": hidden.to_dict(),
            }
        )
    if macros_present:
        issues.append(
            {
                "code": "OMNI-ING-102",
                "severity": "warning",
                "message_ar": "الملف يحتوي على ماكروهات — تم رصدها وتجزئتها ولم تُنفَّذ",
                "message_en": "the file contains macros; they were reported and hashed, never executed",
            }
        )
    if links:
        issues.append(
            {
                "code": "OMNI-ING-103",
                "severity": "warning",
                "message_ar": "الملف يحتوي على روابط خارجية لم تُفتح",
                "message_en": "the file contains external links; none were opened",
                "context": {"links": list(links)},
            }
        )
    if protection.encrypted:
        issues.append(
            {
                "code": "OMNI-ING-104",
                "severity": "info",
                "message_ar": "الملف كان مشفّرًا وتم فتحه بكلمة مرور supplied من المستخدم",
                "message_en": "the file was encrypted and was opened with a supplied password",
                "context": protection.to_dict(),
            }
        )
    for table in tables:
        weak = [
            profile.to_dict() for profile in table.profiles if profile.confidence < LOW_CONFIDENCE
        ]
        if weak:
            issues.append(
                {
                    "code": "OMNI-ING-105",
                    "severity": "warning",
                    "message_ar": "أعمدة بثقة منخفضة في نوع البيانات",
                    "message_en": "columns with low type-inference confidence",
                    "context": {"table": table.name, "columns": weak},
                }
            )
    widened = [
        {"table": table.name, "column": profile.name, "widened_from": profile.widened_from}
        for table in tables
        for profile in table.profiles
        if profile.widened_from
    ]
    if widened:
        issues.append(
            {
                "code": "OMNI-ING-108",
                "severity": "warning",
                "message_ar": (
                    "عمود اتقري في الأول كأرقام صحيحة وفيه كسور بعد كده: "
                    "اتحفظ عشري بالكسور كاملة بدل ما تتقص"
                ),
                "message_en": (
                    "a column sampled as whole numbers holds decimals: it was kept decimal "
                    "with every value intact rather than truncated"
                ),
                "context": {"columns": widened},
            }
        )
    if missing_cached:
        issues.append(
            {
                "code": "OMNI-ING-107",
                "severity": "warning",
                "message_ar": "صيغ بدون قيمة مخزّنة: لم نخترع قيمة ولم نحسبها",
                "message_en": "formulas without a cached value: no value was invented or calculated",
                "context": {"cells": missing_cached},
            }
        )
    if skipped_formulas:
        issues.append(
            {
                "code": "OMNI-ING-106",
                "severity": "info",
                "message_ar": "صيغ خارج المجموعة المدعومة لم تُقارن",
                "message_en": "formulas outside the supported subset were not compared",
                "context": {"skipped": skipped_formulas},
            }
        )
    return tuple(issues)


def ingest(path: Path, options: IngestOptions | None = None) -> IngestResult:
    """Ingest one file and return its tables and report."""
    started = time.perf_counter()
    opts = options or IngestOptions()
    source_path = Path(path)
    if not source_path.exists():
        raise IngestError(
            "source file does not exist", code="OMNI-ING-002", context={"path": str(source_path)}
        )
    data = source_path.read_bytes()
    if not data:
        raise IngestError("source file is empty", code="OMNI-ING-003")
    source_sha = hashlib.sha256(data).hexdigest()
    sniffed = sniff(data, filename=source_path.name)

    protection = ProtectionReport(encrypted=sniffed.encrypted, method="none")
    read_path = source_path
    unlocked = None
    if sniffed.encrypted or is_encrypted(data):
        if not opts.password:
            raise ProtectionError(
                "the workbook is password protected; a password is required to read it",
                code="OMNI-ING-034",
                context={"path": str(source_path), "sha256": source_sha},
            )
        workdir = opts.workdir or (source_path.parent / ".omni-unlock")
        unlocked = unlock(data, opts.password, workdir=workdir, filename=source_path.name)
        protection = ProtectionReport(
            encrypted=True,
            unlocked=True,
            method=unlocked.method,
            detail="decrypted in memory to a temporary file",
        )
        read_path = unlocked.path

    try:
        encoding: str | None = None
        if sniffed.format in {SourceFormat.CSV, SourceFormat.TSV}:
            raw_sheet, encoding = read_text_sheet(
                source_path,
                encoding=opts.encoding,
                delimiter=opts.delimiter or ("\t" if sniffed.format is SourceFormat.TSV else None),
                max_rows=opts.max_rows_per_sheet,
            )
            sheets = [raw_sheet]
        elif sniffed.format is SourceFormat.UNKNOWN:
            # Last resort: if it decodes as text with a delimiter, treat it as CSV.
            _text, guess = decode_text(data[: 256 * 1024])
            encoding = guess.encoding
            raw_sheet, encoding = read_text_sheet(
                source_path,
                encoding=encoding,
                delimiter=opts.delimiter,
                max_rows=opts.max_rows_per_sheet,
            )
            sheets = [raw_sheet]
        else:
            sheets = read_workbook(source_path, source=read_path)

        macros = macro_report(source_path, data)
        hidden_names, very_hidden = hidden_sheets(source_path)
        hidden_rows, hidden_columns = hidden_rows_and_columns(source_path)
        hidden = HiddenContentReport(
            hidden_sheets=hidden_names,
            very_hidden_sheets=very_hidden,
            hidden_rows=hidden_rows,
            hidden_columns=hidden_columns,
            defined_names=defined_names(source_path),
        )
        links = external_links(source_path)

        tables = _build_tables(sheets, source_id=f"src-{source_sha[:12]}", options=opts)

        audits: list[FormulaAudit] = []
        suspects: list[CellRef] = []
        skipped = 0
        if sniffed.format in {SourceFormat.XLSX, SourceFormat.XLSM}:
            cells = formula_cells(read_path)
            audits, suspects, skipped = audit_formulas(
                cells, {sheet.name: sheet.rows for sheet in sheets}
            )
            suspects = [
                CellRef(
                    source_id=f"src-{source_sha[:12]}",
                    sheet=ref.sheet,
                    row=ref.row,
                    column=ref.column,
                )
                for ref in suspects
            ]

        after = hashlib.sha256(source_path.read_bytes()).hexdigest()
        if after != source_sha:
            raise IngestError(
                "source file changed during ingestion; refusing to report a result",
                code="OMNI-ING-004",
                context={"before": source_sha, "after": after},
            )

        report = IngestReport(
            source_path=str(source_path),
            source_sha256=source_sha,
            source_bytes=len(data),
            source_format=sniffed.format,
            encoding=encoding,
            sheets=_sheet_infos(sheets),
            hidden=hidden,
            macros=macros,
            protection=protection,
            external_links=links,
            formulas=tuple(audits),
            hardcoded_suspects=tuple(suspects),
            issues=_issues_for(
                hidden=hidden,
                macros_present=macros.present,
                links=links,
                tables=tables,
                protection=protection,
                skipped_formulas=skipped,
                missing_cached=sum(1 for audit in audits if audit.cached is None),
            ),
            duration_seconds=time.perf_counter() - started,
        )
        return IngestResult(report=report, tables=tuple(tables))
    finally:
        if unlocked is not None:
            unlocked.cleanup()
