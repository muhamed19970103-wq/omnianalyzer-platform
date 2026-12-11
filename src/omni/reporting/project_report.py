"""A report built from a committed dataset version, every number sourced.

The version is the anchor. Its content hash names the exact bytes the figures were
computed from, and those same bytes are written next to the report, so a reader
can hash the file and compare it with the hash printed in the appendix. Nothing
is sampled and nothing is estimated: every figure is a count Polars computed over
the whole table, and the report refuses to build if the bytes on disk do not
match the hash the version was committed with.
"""

from __future__ import annotations

import json
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import polars as pl

from omni.reporting.engine import build, number, paragraph, section, table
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
from omni.reporting.provenance import ProvenanceIndex, ProvenanceRef, file_sha256
from omni.storage.project import Project
from omni.storage.versioning import DatasetVersion

#: The id the report cites for the dataset version it was built from.
SOURCE_ID = "dataset-version"


def _version(project: Project, dataset_id: str, wanted: int | None) -> DatasetVersion:
    """The version asked for, or the newest one, with a named error otherwise."""
    history = project.versions.history(dataset_id)
    if not history:
        raise ReportError(f"البيانات {dataset_id!r} مفيهاش أي نسخة متسجلة في المشروع")
    if wanted is None:
        chosen = history[-1]
    else:
        matches = [item for item in history if item.version == wanted]
        if not matches:
            raise ReportError(
                f"مفيش نسخة {wanted} من {dataset_id!r}؛ الموجود: "
                f"{', '.join(str(item.version) for item in history)}"
            )
        chosen = matches[0]
    return chosen


def _export(project: Project, version: DatasetVersion, folder: Path) -> Path:
    """Write the version's own bytes beside the report and check them against its hash."""
    payload = project.store.get_bytes(version.object_key)
    target = folder / f"{version.dataset_id}-v{version.version}.arrow"
    target.write_bytes(payload)
    digest = file_sha256(target)
    if digest != version.content_hash:
        raise ReportError(
            f"بايتات النسخة {version.version} بتهش لـ{digest[:16]}… "
            f"مش للهاش المسجل {version.content_hash[:16]}…"
        )
    return target


def _itself(value: Decimal) -> Decimal:
    """Hand back a figure already computed over the whole frame."""
    return value


def _figures(frame: pl.DataFrame) -> list[tuple[str, str, str, Decimal]]:
    """The counts the report states, each computed over the whole frame."""
    first = frame.columns[0] if frame.columns else ""
    figures: list[tuple[str, str, str, Decimal]] = [
        ("عدد الصفوف", "Rows", "صف", Decimal(frame.height)),
        ("عدد الأعمدة", "Columns", "عمود", Decimal(frame.width)),
        (
            "صفوف مكررة",
            "Duplicate rows",
            "صف",
            Decimal(frame.height - frame.unique().height),
        ),
        (
            "خلايا فاضية",
            "Null cells",
            "خلية",
            Decimal(sum(int(frame[column].null_count()) for column in frame.columns)),
        ),
    ]
    if first:
        figures.append(
            (
                f"قيم مختلفة في «{first}»",
                f"Distinct values in {first}",
                "قيمة",
                Decimal(int(frame[first].n_unique())),
            )
        )
    return figures


def build_from_version(
    project_root: str | Path,
    dataset_id: str,
    *,
    out: str | Path,
    version: int | None = None,
    title_ar: str = "تقرير بيانات",
    title_en: str = "Data report",
    profession: str = "محاسب قانوني",
) -> dict[str, Any]:
    """Build the report, write it as JSON beside the exported bytes, and say what it says."""
    from omni.commercial.guards import require_export  # noqa: PLC0415 - the gate loads when a report is built

    require_export()
    project = Project.open(Path(project_root))
    # A report is built from an open project, and the project is closed on every
    # way out: on Windows an open connection keeps catalog.db locked, so the
    # folder could not be removed and the next run could not replace it.
    try:
        # صف نسخة قديم ممكن يكون مسجّل هاش المصدر بدل هاش البايتات المخزّنة، والتقرير
        # بيكتب الهاش ده جانب الملف. التصحيح بيتأكد إن البايتات سليمة قبل ما يلمس
        # الصف، وبيتنفّذ قبل القراءة عشان التقرير يطلع بهاش حقيقي.
        try:
            repaired = project.versions.repair_content_hashes()
        except Exception as exc:
            raise ReportError(
                "سجل النسخة بيسجّل هاش غير هاش بايتاته، والبايتات نفسها مش سليمة في "
                f"المخزن، فالتقرير بيقف بدل ما يبني على بيانات مش مؤكدة: {exc}"
            ) from exc
        chosen = _version(project, dataset_id, version)
        frame = pl.from_arrow(project.versions.materialise(chosen))
        if not isinstance(frame, pl.DataFrame):
            raise ReportError(f"النسخة {chosen.version} ما اتحولتش لجدول")
        target = Path(out)
        target.parent.mkdir(parents=True, exist_ok=True)
        exported = _export(project, chosen, target.parent)
        ref = ProvenanceRef(
            source_id=SOURCE_ID,
            path=exported.name,
            sha256=chosen.content_hash,
            quote=f"{chosen.dataset_id} v{chosen.version} ({chosen.rows} rows)",
            anchor=f"v{chosen.version}",
        )
        rows = [
            [
                number(
                    label_ar,
                    label_en,
                    partial(_itself, value),
                    unit=unit,
                    ref=ref,
                )
            ]
            for label_ar, label_en, unit, value in _figures(frame)
        ]
        body = section(
            "النسخة المقاسة",
            "The version measured",
            [
                paragraph(
                    f"التقرير مبني على النسخة {chosen.version} من «{chosen.dataset_id}»، "
                    f"وهاش محتواها {chosen.content_hash}.",
                    f"Built from version {chosen.version} of {chosen.dataset_id}, "
                    f"content hash {chosen.content_hash}.",
                ),
                table("الأرقام", "The figures", ["المؤشر"], ["Measure"], rows),
            ],
        )
        report = build(
            title_ar,
            title_en,
            profession=profession,
            sections=[body],
            sources={
                SOURCE_ID: {
                    "path": exported.name,
                    "sha256": chosen.content_hash,
                    "quote": ref.quote,
                    "anchor": ref.anchor,
                }
            },
            root=target.parent,
            stamp=str(chosen.created_at)[:10],
        )
        payload = report.to_dict()
        payload["dataset"] = chosen.to_dict()
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        return {
            "report": str(target),
            "source": str(exported),
            "dataset_id": chosen.dataset_id,
            "version": chosen.version,
            "content_hash": chosen.content_hash,
            "source_bytes": exported.stat().st_size,
            "numbers": sum(1 for _ in report.numbers()),
            "sources": [item.to_dict() for item in report.sources()],
            "repaired_versions": [list(item) for item in repaired],
        }
    finally:
        project.close()


def _ref_from(payload: dict[str, Any]) -> ProvenanceRef:
    """One source row of the appendix, back as a reference."""
    return ProvenanceRef(
        source_id=str(payload["source_id"]),
        path=str(payload["path"]),
        sha256=str(payload["sha256"]),
        page=int(payload["page"]) if payload.get("page") is not None else None,
        quote=str(payload.get("quote", "")),
        anchor=str(payload.get("anchor", "")),
    )


def _cell(raw: object, refs: dict[str, ProvenanceRef]) -> object:
    """One table cell, back as the cell it was written from.

    A stored figure is read as the decimal text it was saved as, never through a
    float: reopening a report cannot change a digit in it.
    """
    if not isinstance(raw, dict):
        return str(raw)
    source_id = str(raw.get("source_id", ""))
    if source_id not in refs:
        raise ReportError(f"{raw.get('label_ar', '')}: its source {source_id!r} is not in the file")
    ref = refs[source_id]
    if "expression" in raw:
        return FormulaCell(
            label_ar=str(raw["label_ar"]),
            label_en=str(raw["label_en"]),
            expression=str(raw["expression"]),
            dependencies=tuple(str(item) for item in raw.get("dependencies", ())),
            unit=str(raw.get("unit", "")),
            ref=ref,
            note_ar=str(raw.get("note_ar", "")),
        )
    return NumberCell(
        label_ar=str(raw["label_ar"]),
        label_en=str(raw["label_en"]),
        value=Decimal(str(raw["value"])),
        unit=str(raw.get("unit", "")),
        ref=ref,
        note_ar=str(raw.get("note_ar", "")),
    )


def _block(raw: dict[str, Any], refs: dict[str, ProvenanceRef]) -> Any:
    """One block of a saved report, back as a paragraph, a table or a figure."""
    kind = str(raw.get("kind", ""))
    if kind == "paragraph":
        return Paragraph(text_ar=str(raw["ar"]), text_en=str(raw["en"]))
    if kind == "table":
        return Table(
            caption_ar=str(raw["caption_ar"]),
            caption_en=str(raw["caption_en"]),
            headers_ar=tuple(str(item) for item in raw["headers_ar"]),
            headers_en=tuple(str(item) for item in raw["headers_en"]),
            rows=tuple(tuple(_cell(cell, refs) for cell in row) for row in raw["rows"]),
        )
    if kind == "figure":
        image = raw.get("image_path")
        # A picture is only there when the file is: a report reopened on another
        # machine shows the chart's caption, not a broken box.
        drawn = str(image) if image and Path(str(image)).is_file() else None
        return Figure(
            chart_id=str(raw["chart_id"]),
            spec_path=str(raw["spec_path"]),
            caption_ar=str(raw["caption_ar"]),
            caption_en=str(raw["caption_en"]),
            image_path=drawn,
            alt_ar=str(raw.get("alt_ar", "")),
            alt_en=str(raw.get("alt_en", "")),
        )
    raise ReportError(f"a saved report carries a block this build does not know: {kind!r}")


def load_report(path: str | Path) -> Report:
    """Re-read a built report: its sections, its figures, and its source index.

    This used to come back with the index only and no sections, so a report
    mailed three months ago could be checked and not shown. An auditor asking
    "what did we send" is the whole reason the file is kept.
    """
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    root = Path(path).parent
    refs = {str(item["source_id"]): _ref_from(item) for item in payload.get("sources", [])}
    sections = tuple(
        Section(
            heading_ar=str(raw["heading_ar"]),
            heading_en=str(raw["heading_en"]),
            blocks=tuple(_block(block, refs) for block in raw["blocks"]),
        )
        for raw in payload.get("sections", [])
    )
    return Report(
        title_ar=payload["title_ar"],
        title_en=payload["title_en"],
        profession=payload["profession"],
        sections=sections,
        index=ProvenanceIndex.from_refs(refs.values(), root),
        client_ar=str(payload.get("client_ar", "")),
        client_en=str(payload.get("client_en", "")),
        stamp=str(payload.get("stamp", "")),
    )
