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
from omni.reporting.model import Report, ReportError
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
    )
    payload = report.to_dict()
    payload["dataset"] = chosen.to_dict()
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8"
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


def load_report(path: str | Path) -> Report:
    """Re-read a built report's index so a caller can verify it again later."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    root = Path(path).parent
    sources = {
        item["source_id"]: {
            "path": item["path"],
            "sha256": item["sha256"],
            "quote": item.get("quote", ""),
            "anchor": item.get("anchor", ""),
        }
        for item in payload.get("sources", [])
    }
    return Report(
        title_ar=payload["title_ar"],
        title_en=payload["title_en"],
        profession=payload["profession"],
        sections=(),
        index=ProvenanceIndex.from_mapping(sources, root),
    )
