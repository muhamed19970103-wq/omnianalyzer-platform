"""The import gate: a file is checked at the door, before any analysis reads it.

A wrong file that reaches the analysis layers is worse than a rejected one. It
does not fail loudly: it produces a plausible number from the wrong column, a
total that is the sum of a column of text, a date column read as text, or a
file whose delimiter was guessed wrong and whose one "column" is the whole line.
Every one of those is a figure a person will act on.

This module is the gate in front of that. It looks at what the import path
already computed (``omni.imports.service.preview`` gives the kind, the columns
and the first rows), and answers three questions in order:

* is this the kind of file it says it is, with columns that can be told apart;
* can every value in a money column and a date column actually be read, by the
  same readers the normalization layer uses;
* does anything else in the file make an analysis of it a lie (an empty column,
  duplicate rows, a broken encoding, a first row that is data, not headers).

The answer is a :class:`ImportVerdict`: ``admit``, ``review`` or ``reject``, the
findings with their Arabic sentences, and a ledger entry for every decision, so
"why was this file stopped" has an answer that outlives the screen.

Two things this module deliberately does not do: it never repairs a value (a
repaired cell is a defect, not a fix), and it never decides what a number means.
It only decides whether the file may enter.

Wiring: :func:`check_file` runs the preview the caller hands it, so the call site
owns one import and no logic::

    from omni.imports.service import preview

    verdict = check_file(request, preview=preview)
    verdict.raise_if_rejected()

The preview is passed in rather than imported here: ``omni.imports`` sits above
validation, and a lower layer that reaches up breaks the layering the whole tree
is checked against.

``ImportRejected`` is a ``ValueError`` whose message is already Arabic, which is
the contract ``omni.imports.service`` keeps for errors it shows as they are.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PureWindowsPath
from typing import Any, Final

from omni.core.errors import Severity
from omni.normalization.dates import read_date
from omni.normalization.numbers import read_number
from omni.normalization.text import text_key
from omni.validation.codes import PROJECT_RULES
from omni.validation.findings import Finding, ValidationReport, finding, report
from omni.validation.ledger import DecisionLedger

#: The three answers the gate gives, in the order a caller reads them.
ADMIT: Final[str] = "admit"
REVIEW: Final[str] = "review"
REJECT: Final[str] = "reject"

#: Header words, folded to a key, that say "this column holds money".
MONEY_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "مبلغ",
        "المبلغ",
        "اجمالي",
        "الاجمالي",
        "اجمالي فرعي",
        "قيمه",
        "القيمه",
        "سعر",
        "السعر",
        "صافي",
        "الصافي",
        "ضريبه",
        "الضريبه",
        "رصيد",
        "الرصيد",
        "مدين",
        "دائن",
        "تكلفه",
        "مصروف",
        "ايراد",
        "total",
        "subtotal",
        "amount",
        "price",
        "value",
        "net",
        "tax",
        "vat",
        "balance",
        "debit",
        "credit",
        "cost",
        "revenue",
        "gross",
    }
)

#: Header words that say "this column holds a date".
DATE_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "تاريخ",
        "التاريخ",
        "يوم",
        "اليوم",
        "استحقاق",
        "تاريخ الاستحقاق",
        "date",
        "day",
        "due",
        "due date",
        "issued",
        "invoice date",
        "period",
    }
)

#: Header shapes a reader invents when the file has no header row at all.
UNNAMED_HEADERS: Final[frozenset[str]] = frozenset(
    {"", "unnamed", "column", "col", "field", "عمود", "حقل", "بدون اسم"}
)

#: What a wrong encoding leaves behind in a cell.
REPLACEMENT: Final[str] = "\ufffd"

#: Characters that mean "a delimiter sat inside a value".
DELIMITER_HINTS: Final[tuple[str, ...]] = (";", ",", "\t", "|")

#: How many rows of evidence a finding carries at most, to stay readable.
EVIDENCE_ROWS: Final[int] = 5


class ImportRejectedError(ValueError):
    """A file the gate stopped, with the verdict that stopped it.

    It is a ``ValueError`` on purpose: the import service shows a ``ValueError``
    whose message is already Arabic exactly as it is, so the sentence the gate
    wrote is the sentence the user reads, not a wrapper around it.
    """

    def __init__(self, verdict: ImportVerdict) -> None:
        """Keep the verdict, and speak the sentence it wrote."""
        self.verdict = verdict
        super().__init__(verdict.summary_ar())


@dataclass(frozen=True, slots=True)
class ImportVerdict:
    """What the gate decided about one file, and why."""

    subject: str
    decision: str
    report: ValidationReport
    ledger: DecisionLedger
    kind: str = ""
    row_count: int = 0
    columns: tuple[str, ...] = ()
    checks_run: int = 0
    notes_ar: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """True only when the file may enter analysis with no remark."""
        return self.decision == ADMIT

    @property
    def blocked(self) -> bool:
        """True when the file must not enter analysis."""
        return self.decision == REJECT

    def raise_if_rejected(self) -> None:
        """Stop the import path with the Arabic sentence the screen shows."""
        if self.decision == REJECT:
            raise ImportRejectedError(self)

    def summary_ar(self) -> str:
        """One Arabic sentence: what happened to this file and what to do."""
        if self.decision == REJECT:
            first = self.report.errors[0] if self.report.errors else None
            detail = f" أول سبب: {first.message_ar}" if first else ""
            return f"الملف «{self.subject}» اتمسك قبل التحليل.{detail}"
        if self.decision == REVIEW:
            return (
                f"الملف «{self.subject}» محتاج مراجعة بشرية قبل التحليل: "
                f"{len(self.report.warnings)} ملاحظة، ومفيش خطأ مانع."
            )
        return f"الملف «{self.subject}» عدّى {self.checks_run} فحص ودخل التحليل."

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the log, the screen and the audit trail."""
        return {
            "subject": self.subject,
            "decision": self.decision,
            "kind": self.kind,
            "row_count": self.row_count,
            "columns": list(self.columns),
            "checks_run": self.checks_run,
            "summary_ar": self.summary_ar(),
            "notes_ar": list(self.notes_ar),
            "report": self.report.to_dict(),
            "ledger_entries": len(self.ledger.entries),
        }


def _folded(value: Any) -> str:
    """The comparable form of a header or a cell label."""
    return text_key(str(value)).strip()


def _is_empty(value: Any) -> bool:
    """An empty cell is ``None`` or whitespace, never the number zero."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _is_number(value: Any) -> bool:
    """A value a spreadsheet handed over already as a number."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _column_is_money(header: Any, override: Sequence[str]) -> bool:
    key = _folded(header)
    if key in {_folded(name) for name in override}:
        return True
    return key in MONEY_HEADERS or any(key.startswith(word) for word in ("مبلغ ", "اجمالي "))


def _column_is_date(header: Any, override: Sequence[str]) -> bool:
    key = _folded(header)
    if key in {_folded(name) for name in override}:
        return True
    return key in DATE_HEADERS or "تاريخ" in key


def _looks_unnamed(header: Any, position: int) -> bool:
    key = _folded(header)
    if key in UNNAMED_HEADERS:
        return True
    invented = {f"column{position}", f"عمود{position}"}
    return key.startswith("unnamed") or key in invented


def _column_letters(position: int) -> str:
    """The letter name a spreadsheet would give this column position."""
    name = ""
    number = position
    while number > 0:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name


def _duplicate_headers(columns: Sequence[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for column in columns:
        key = _folded(column)
        counts[key] = counts.get(key, 0) + 1
    return {key: count for key, count in counts.items() if count > 1}


def _header_row_looks_like_data(columns: Sequence[Any]) -> str | None:
    """A sample of the "headers" when every one of them reads as a number or date."""
    if not columns:
        return None
    readable = 0
    for column in columns:
        text = str(column).strip()
        if not text:
            continue
        if read_number(text).value is not None or read_date(text).ok:
            readable += 1
    if readable and readable == len([c for c in columns if str(c).strip()]):
        return "، ".join(str(column) for column in columns[:EVIDENCE_ROWS])
    return None


def _row_key(row: Sequence[Any]) -> tuple[str, ...]:
    return tuple("" if value is None else _folded(value) for value in row)


def _duplicate_rows(rows: Sequence[Sequence[Any]]) -> tuple[int, int]:
    """How many rows repeat an earlier one, and where the first repeat sits."""
    seen: set[tuple[str, ...]] = set()
    duplicates = 0
    first = 0
    for index, row in enumerate(rows, start=2):
        key = _row_key(row)
        if not any(key):
            continue
        if key in seen:
            duplicates += 1
            first = first or index
        else:
            seen.add(key)
    return duplicates, first


def _replacement_cells(rows: Iterable[Sequence[Any]]) -> int:
    return sum(
        1 for row in rows for cell in row if isinstance(cell, str) and REPLACEMENT in cell
    )


def _money_failures(values: Sequence[Any]) -> tuple[int, str, int, str]:
    """The first unreadable money value in a column, and how many there are."""
    count = 0
    first_cell = ""
    first_row = 0
    first_reason = ""
    for index, value in enumerate(values, start=2):
        if _is_empty(value) or _is_number(value):
            continue
        reading = read_number(str(value))
        if reading.value is not None:
            continue
        count += 1
        if not first_cell:
            first_cell = str(value)
            first_row = index
            first_reason = reading.reason_ar or "مش رقم مقروء"
    return count, first_cell, first_row, first_reason


def _date_failures(values: Sequence[Any]) -> tuple[int, str, int, str]:
    """The first unreadable date value in a column, and how many there are."""
    count = 0
    first_cell = ""
    first_row = 0
    first_reason = ""
    for index, value in enumerate(values, start=2):
        if _is_empty(value) or _is_number(value):
            continue
        reading = read_date(str(value))
        if reading.ok:
            continue
        count += 1
        if not first_cell:
            first_cell = str(value)
            first_row = index
            first_reason = reading.reason_ar or "مش تاريخ مقروء"
    return count, first_cell, first_row, first_reason


def _column_scans(
    columns: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    *,
    subject: str,
    money_columns: Sequence[str],
    date_columns: Sequence[str],
) -> tuple[list[Finding], list[str]]:
    """Read every value of every money column and every date column.

    A column is judged by its header, and its values are read by the same readers
    the normalization layer uses, so the gate and the analysis cannot disagree
    about what a value is.
    """
    found: list[Finding] = []
    notes: list[str] = []
    for position, column in enumerate(columns):
        values = [row[position] for row in rows if position < len(row)]
        if _column_is_money(column, money_columns):
            count, cell, row, reason = _money_failures(values)
            if count:
                found.append(
                    finding(
                        "OMNI-VAL-065",
                        subject=subject,
                        column=str(column),
                        count=count,
                        cell=cell,
                        row=row,
                        reason=reason,
                    )
                )
            elif values and all(_is_number(value) for value in values if not _is_empty(value)):
                notes.append(
                    f"العمود «{column}» وصل أرقام من الملف نفسه، وهتتحول Decimal بنص الخانة"
                )
        elif _column_is_date(column, date_columns):
            count, cell, row, reason = _date_failures(values)
            if count:
                found.append(
                    finding(
                        "OMNI-VAL-066",
                        subject=subject,
                        column=str(column),
                        count=count,
                        cell=cell,
                        row=row,
                        reason=reason,
                    )
                )
    return found, notes


def inspect_table(
    columns: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    *,
    subject: str,
    delimiter: str | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
) -> tuple[list[Finding], list[str], int]:
    """Every check the gate runs on columns and rows, in one place.

    Returns the findings, the notes for the screen, and how many checks ran.
    A check that had nothing to look at still counts as run, so the count in
    the verdict means "we looked", not "we found".
    """
    found: list[Finding] = []
    notes: list[str] = []
    checks = 0

    checks += 1
    if not rows:
        found.append(finding("OMNI-VAL-060", subject=subject, file=subject))
        return found, notes, checks

    checks += 1
    duplicates = _duplicate_headers(columns)
    for column, count in duplicates.items():
        found.append(
            finding("OMNI-VAL-062", subject=subject, column=column or "بلا اسم", count=count)
        )

    checks += 1
    for position, column in enumerate(columns, start=1):
        if _looks_unnamed(column, position):
            label = str(column).strip() or _column_letters(position)
            found.append(
                finding("OMNI-VAL-063", subject=subject, position=position, column=label)
            )

    checks += 1
    sample = _header_row_looks_like_data(columns)
    if sample:
        found.append(finding("OMNI-VAL-064", subject=subject, sample=sample))

    checks += 1
    if len(columns) == 1:
        hints = [hint for hint in (delimiter, *DELIMITER_HINTS) if hint]
        inside = sum(
            1
            for row in rows
            for cell in row
            if isinstance(cell, str) and any(hint in cell for hint in hints)
        )
        if inside:
            found.append(
                finding(
                    "OMNI-VAL-061",
                    subject=subject,
                    file=subject,
                    rows=inside,
                    delimiter=delimiter or hints[0],
                )
            )

    checks += 1
    broken = _replacement_cells(rows)
    if broken:
        found.append(finding("OMNI-VAL-069", subject=subject, count=broken))

    checks += 1
    empty_columns = [
        str(column)
        for position, column in enumerate(columns)
        if all(_is_empty(row[position]) for row in rows if position < len(row))
    ]
    for column in empty_columns:
        found.append(finding("OMNI-VAL-067", subject=subject, column=column or "بلا اسم"))

    checks += 1
    column_findings, column_notes = _column_scans(
        columns, rows, subject=subject, money_columns=money_columns, date_columns=date_columns
    )
    found.extend(column_findings)
    notes.extend(column_notes)

    checks += 1
    repeated, first = _duplicate_rows(rows)
    if repeated:
        found.append(finding("OMNI-VAL-068", subject=subject, count=repeated, first=first))

    return found, notes, checks


def _decide(findings: Sequence[Finding]) -> str:
    """Errors stop the file, warnings send it to a person, nothing admits it."""
    if any(item.severity in {Severity.ERROR, Severity.FATAL} for item in findings):
        return REJECT
    if any(item.severity is Severity.WARNING for item in findings):
        return REVIEW
    return ADMIT


def _record(ledger: DecisionLedger, subject: str, decision: str, report_: ValidationReport,
            kind: str) -> None:
    """Put every finding and the decision itself in the ledger, in order."""
    for item in report_.findings:
        ledger.record_finding(item)
    ledger.record(
        kind={"reject": "reject", "review": "review", "admit": "accept"}[decision],
        subject=subject,
        before=kind,
        after=decision,
        reason_ar=report_.arabic_summary(),
        source=PROJECT_RULES,
    )


def finish_verdict(
    *,
    subject: str,
    found: Sequence[Finding],
    notes: Sequence[str],
    checks: int,
    kind: str,
    ledger: DecisionLedger | None,
    row_count: int,
    columns: Sequence[Any],
) -> ImportVerdict:
    """Turn findings into a decision, record it, and hand back the verdict.

    Every door in front of the analysis layers ends here, so a table that came
    from a file, a saved dataset, a connector or a database is judged by one
    rule: errors stop it, warnings send it to a person, nothing admits it.
    """
    decision = _decide(found)
    items = list(found)
    if decision == ADMIT:
        items.append(finding("OMNI-VAL-071", subject=subject, file=subject, checks=checks))
    report_ = report(subject, *items)
    if decision == REVIEW:
        reasons = "؛ ".join(item.message_ar for item in report_.warnings[:3])
        report_ = report(subject, *items, finding("OMNI-VAL-072", subject=subject, file=subject,
                                                  reasons=reasons))
    book = ledger if ledger is not None else DecisionLedger()
    _record(book, subject, decision, report_, kind)
    return ImportVerdict(
        subject=subject,
        decision=decision,
        report=report_,
        ledger=book,
        kind=kind,
        row_count=row_count,
        columns=tuple(str(column) for column in columns),
        checks_run=checks,
        notes_ar=tuple(notes),
    )


def check_preview(
    request: Any,
    preview: Any,
    *,
    ledger: DecisionLedger | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
) -> ImportVerdict:
    """Check one import preview the import path already produced."""
    # The ledger names the file, never the folder it came from. `PureWindowsPath`
    # because a Windows path has to give up its file name on any machine that runs
    # this test: splitting on "/" left the whole path on Windows, and `Path` keeps
    # the backslashes on Linux.
    subject = PureWindowsPath(getattr(request, "path", "ملف")).name
    columns = tuple(getattr(preview, "columns", ()) or ())
    rows = tuple(getattr(preview, "rows", ()) or ())
    kind = str(getattr(preview, "kind", ""))
    found, notes, checks = inspect_table(
        columns,
        rows,
        subject=subject,
        delimiter=getattr(request, "delimiter", None) or getattr(preview, "delimiter", None),
        money_columns=money_columns,
        date_columns=date_columns,
    )

    checks += 1
    declared = str(getattr(request, "path", "")).rsplit(".", 1)[-1].lower() if getattr(
        request, "path", None
    ) else ""
    # A generic suffix that was sniffed into a real kind is not a mismatch: the
    # import service already told the screen what it found.
    sniffed_generic = declared in {"txt", "dat", "log", ""} and kind in {"csv", "tsv"}
    mismatched = declared and kind and not kind.startswith("plugin:") and declared not in kind
    if mismatched and not sniffed_generic:
        found.append(finding("OMNI-VAL-070", subject=subject, declared=declared, detected=kind))

    return finish_verdict(
        subject=subject,
        found=found,
        notes=notes,
        checks=checks,
        kind=kind,
        ledger=ledger,
        row_count=int(getattr(preview, "row_count", 0) or len(rows)),
        columns=columns,
    )


def check_file(
    request: Any,
    *,
    preview: Callable[[Any, int], Any],
    ledger: DecisionLedger | None = None,
    limit: int | None = None,
    money_columns: Sequence[str] = (),
    date_columns: Sequence[str] = (),
) -> ImportVerdict:
    """Run the import preview and check it, in one call.

    The preview is passed in, not imported: the import service sits in a higher
    layer than validation, and a lower layer that reaches up is exactly what the
    architecture rule forbids. The call site owns the import and hands the
    function over, so the gate still runs the real preview the screen would run.
    """
    limit_ = 20 if limit is None else limit
    preview_ = preview(request, limit_)
    return check_preview(
        request,
        preview_,
        ledger=ledger,
        money_columns=money_columns,
        date_columns=date_columns,
    )


__all__ = [
    "ADMIT",
    "REJECT",
    "REVIEW",
    "ImportRejectedError",
    "ImportVerdict",
    "check_file",
    "check_preview",
    "finish_verdict",
    "inspect_table",
]
