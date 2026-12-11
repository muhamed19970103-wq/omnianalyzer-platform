"""Build a report from declared sections, computing every number once.

A figure is computed by the engine and then stored with the value it produced,
so the report and the engine cannot disagree: the renderer prints the stored
value, and the test compares it with a fresh call.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from omni.commercial import active
from omni.licensing.models import Feature
from omni.reporting.model import (
    Figure,
    FormulaCell,
    NumberCell,
    Paragraph,
    Report,
    ReportError,
    Section,
    Table,
)
from omni.reporting.provenance import ProvenanceIndex, ProvenanceRef
from omni.rules.approval import ApprovalState, approval_flag

__all__ = ["build", "figure", "formula", "number", "paragraph", "section", "table"]


def _decimal(value: object, label: str) -> Decimal:
    """Read a computed value exactly, refusing a float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ReportError(f"{label}: the engine returned a float; return a Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise ReportError(f"{label}: {value!r} is not a number") from exc


def number(
    label_ar: str,
    label_en: str,
    compute: Callable[[], object],
    *,
    unit: str,
    ref: ProvenanceRef,
    places: int | None = None,
    note_ar: str = "",
) -> NumberCell:
    """Compute a figure now and keep it with the source it came from."""
    value = _decimal(compute(), label_ar or label_en)
    if places is not None:
        value = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return NumberCell(
        label_ar=label_ar,
        label_en=label_en,
        value=value,
        unit=unit,
        ref=ref,
        note_ar=note_ar,
    )


def formula(
    label_ar: str,
    label_en: str,
    expression: str,
    *,
    dependencies: Sequence[str],
    unit: str,
    ref: ProvenanceRef,
    note_ar: str = "",
) -> FormulaCell:
    """A derived figure, written as a live formula over the labels it names."""
    return FormulaCell(
        label_ar=label_ar,
        label_en=label_en,
        expression=expression,
        dependencies=tuple(dependencies),
        unit=unit,
        ref=ref,
        note_ar=note_ar,
    )


def table(
    caption_ar: str,
    caption_en: str,
    headers_ar: Sequence[str],
    headers_en: Sequence[str],
    rows: Iterable[Sequence[object]],
) -> Table:
    """Assemble a table, keeping every cell as given."""
    return Table(
        caption_ar=caption_ar,
        caption_en=caption_en,
        headers_ar=tuple(headers_ar),
        headers_en=tuple(headers_en),
        rows=tuple(tuple(row) for row in rows),
    )


def paragraph(text_ar: str, text_en: str) -> Paragraph:
    """One paragraph in both languages."""
    return Paragraph(text_ar=text_ar, text_en=text_en)


def figure(chart_id: str, spec_path: str, caption_ar: str, caption_en: str) -> Figure:
    """A hook where the visualization engine's chart is embedded."""
    if not chart_id.strip():
        raise ReportError("a figure needs a chart_id")
    return Figure(
        chart_id=chart_id,
        spec_path=spec_path,
        caption_ar=caption_ar,
        caption_en=caption_en,
    )


def section(
    heading_ar: str,
    heading_en: str,
    blocks: Sequence[Paragraph | Table | Figure],
    *,
    break_before: bool = False,
) -> Section:
    """One section with its blocks in order."""
    return Section(
        heading_ar=heading_ar,
        heading_en=heading_en,
        blocks=tuple(blocks),
        break_before=break_before,
    )


def build(
    title_ar: str,
    title_en: str,
    *,
    profession: str,
    sections: Sequence[Section],
    sources: Mapping[str, Mapping[str, Any]],
    root: str | Path = ".",
    client_ar: str = "",
    client_en: str = "",
    stamp: str = "",
    unreviewed_packs: Sequence[str] = (),
) -> Report:
    """Assemble the report and check every cited source against the disk.

    ``unreviewed_packs`` names the packs behind the report that no qualified
    professional has signed. The words on the page are built here, from the one
    function that owns them, and they always name those packs: a client or an
    auditor reading the printed file has to know which rules produced the
    figures, and a warning that says only "not approved" discloses nothing.
    """
    active.guard(Feature.REPORT)
    flag = (
        approval_flag(ApprovalState.UNREVIEWED, packs=unreviewed_packs) if unreviewed_packs else ""
    )
    index = ProvenanceIndex.from_mapping(sources, root)
    report = Report(
        title_ar=title_ar,
        title_en=title_en,
        profession=profession,
        sections=tuple(sections),
        index=index,
        client_ar=client_ar,
        client_en=client_en,
        stamp=stamp,
        approval_flag=flag,
    )
    for cell in report.sourced():
        if cell.ref.source_id not in sources:
            raise ReportError(f"{cell.label_ar}: source {cell.ref.source_id!r} is not declared")
        index.add(cell.ref)
    report.check()
    return report
