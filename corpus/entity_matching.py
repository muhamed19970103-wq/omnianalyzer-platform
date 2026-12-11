"""Precision and recall for entity matching, synthetic and real kept apart.

The addendum (P21-31) asks for one thing above all: the two numbers must never be
reported as one. ``corpus/metrics.py`` already refuses to merge them, but nothing
fed it a matching measurement, so the only matching figures in the tree came from
``omni.analysis.cross_source.benchmark``, which generates its corpus and therefore
describes synthetic data only, without saying so in the shape of the report.

This module is the missing producer. It reads a labelled file of sightings, builds
every record through the real adapters (Excel row, PDF text, database row), scores
the reconciliation with ``benchmark.evaluate``, and hands the counts to
``corpus.metrics.report`` in the shape that function demands: one section per type,
one line per split, and no combined figure anywhere.

The labels are the part no code can generate. A real corpus is a set of documents
someone owns, with the answer written down by a person who read them, and the
repository's policy for that is already written: ``corpus/README.md`` and
``docs/anonymization.md``. Until such a file exists, the ``real`` section of the
report is empty and says so. It is not filled with a zero, because a zero is a
measurement and an empty section is not.

    python corpus/entity_matching.py corpus/entity_matching/synthetic_labelled.json
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

TYPES = ("synthetic", "real")
SPLITS = ("train", "dev", "test")
SOURCES = ("excel", "pdf", "database")

#: What a real file has to carry before it may be measured as real.
ANONYMISATION_KEYS = ("anonymised", "anonymisation")


def _metrics_module() -> Any:
    """Load ``corpus/metrics.py`` by path: the corpus folder is not a package."""
    path = ROOT / "corpus" / "metrics.py"
    spec = importlib.util.spec_from_file_location("corpus_metrics", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"مش قادر أحمّل {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record(sighting: dict[str, Any]) -> Any:
    """One sighting, read through the adapter that its source really uses.

    The import stays inside the function so the module can be read, and its usage
    printed, without the package installed.
    """
    from omni.analysis.cross_source import (
        from_database_row,
        from_excel_row,
        from_pdf_text,
    )

    source = sighting.get("source")
    record_id = str(sighting.get("record_id", ""))
    if not record_id:
        raise ValueError("كل رؤية لازم يكون لها record_id")
    if source == "excel":
        record, _report = from_excel_row(
            sighting["fields"],
            sheet=str(sighting.get("sheet", "s")),
            row_number=int(sighting.get("row_number", 2)),
            uri=str(sighting.get("uri", "corpus.xlsx")),
            record_id=record_id,
        )
        return record
    if source == "pdf":
        record, _report = from_pdf_text(
            str(sighting["text"]),
            uri=str(sighting.get("uri", "corpus.pdf")),
            page=str(sighting.get("page", "")) or None,
            record_id=record_id,
        )
        return record
    if source == "database":
        record, _report = from_database_row(
            sighting["fields"],
            uri=str(sighting.get("uri", "db://corpus")),
            table=str(sighting.get("table", "customers")),
            key=str(sighting.get("key", record_id)),
            record_id=record_id,
        )
        return record
    raise ValueError(f"مصدر مش معروف: {source!r} — المسموح {SOURCES}")


def _check_anonymised(document: dict[str, Any], name: str) -> None:
    """A real file is measured only after the policy in ``corpus/README.md``."""
    missing = [key for key in ANONYMISATION_KEYS if key not in document]
    if missing:
        raise ValueError(
            f"{name}: ملف real من غير {missing} — corpus/README.md بيطلب إخفاء هوية موثّق "
            f"في docs/anonymization.md وre_detect_findings = 0"
        )
    if not document.get("anonymised"):
        raise ValueError(f"{name}: ملف real مكتوب إنه مش مخفي الهوية")
    findings = document.get("anonymisation", {}).get("re_detect_findings")
    if findings != 0:
        raise ValueError(f"{name}: إعادة الفحص لقت {findings} نتيجة، لازم صفر")


def score(document: dict[str, Any], name: str = "corpus") -> dict[str, Any]:
    """Score one labelled file: the counts ``corpus/metrics.py`` consumes."""
    kind = document.get("type")
    if kind not in TYPES:
        raise ValueError(f"{name}: النوع {kind!r} مش واحد من {TYPES}")
    split = document.get("split")
    if split not in SPLITS:
        raise ValueError(f"{name}: التقسيم {split!r} مش واحد من {SPLITS}")
    if kind == "real":
        _check_anonymised(document, name)

    sightings = document.get("sightings") or []
    labels = document.get("labels") or {}
    if not sightings:
        raise ValueError(f"{name}: مفيش رؤى في الملف")
    ids = {str(sighting.get("record_id", "")) for sighting in sightings}
    unlabelled = sorted(ids - set(labels))
    if unlabelled:
        raise ValueError(f"{name}: رؤى من غير علامة: {unlabelled}")
    extra = sorted(set(labels) - ids)
    if extra:
        raise ValueError(f"{name}: علامات لرؤى مش موجودة: {extra}")

    from omni.analysis.cross_source.benchmark import evaluate

    records = tuple(_record(sighting) for sighting in sightings)
    truth = {record_id: str(label) for record_id, label in labels.items()}
    report = evaluate(records, truth)
    return {
        "name": name,
        "type": kind,
        "split": split,
        "tp": report.merged_correct,
        "fp": report.false_merges,
        "fn": report.missed,
        "true_pairs": report.true_pairs,
        "compared_pairs": report.compared_pairs,
        "surfaced_recall": round(report.surfaced_recall, 4),
        "conflict_precision": round(report.conflict_precision, 4),
    }


def report(documents: dict[str, dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """Per type, per split, with the real section left empty when nothing is real."""
    scored = [score(document, name) for name, document in sorted(documents.items())]
    return _metrics_module().report(scored)


def load(path: Path) -> dict[str, Any]:
    """Read one labelled file from disk."""
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    """Print the report for the files named on the command line."""
    if not argv:
        sys.stdout.write("usage: python corpus/entity_matching.py <labelled.json>...\n")
        return 2
    documents = {str(Path(arg).name): load(Path(arg)) for arg in argv}
    sys.stdout.write(json.dumps(report(documents), ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
