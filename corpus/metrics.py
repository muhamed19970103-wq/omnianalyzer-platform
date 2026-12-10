"""Precision and recall, reported separately for synthetic and real data.

The addendum is explicit: report precision/recall separately for synthetic and real
data, and never merge them. So this module has no function that produces a single
combined number - the report is always a section per type, and asking for a merge is an
error rather than a value someone could quote by accident.

    python corpus/metrics.py corpus/metrics.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TYPES = ("synthetic", "real")


def precision_recall(tp: int, fp: int, fn: int) -> dict[str, Any]:
    """Precision/recall from counts. Undefined is ``None``, never ``0.0``."""
    for name, value in (("tp", tp), ("fp", fp), ("fn", fn)):
        if value < 0:
            raise ValueError(f"{name} مش ممكن يكون سالب")
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall}


def report(records: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """Per type, per split. No combined figure is produced anywhere."""
    buckets: dict[str, dict[str, list[dict[str, Any]]]] = {kind: {} for kind in TYPES}
    for record in records:
        kind = record.get("type")
        if kind not in TYPES:
            raise ValueError(
                f"النوع {kind!r} مش واحد من {TYPES}: مفيش قسم له، وما ينفعش يتحسب في قسم تاني"
            )
        split = record.get("split")
        if not split:
            raise ValueError("كل قياس لازم يكون له split")
        buckets[kind].setdefault(split, []).append(record)
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for kind in TYPES:
        out[kind] = {
            split: precision_recall(
                sum(item["tp"] for item in items),
                sum(item["fp"] for item in items),
                sum(item["fn"] for item in items),
            )
            for split, items in sorted(buckets[kind].items())
        }
    return out


def merged(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
    """Refuses to exist: a single number across synthetic and real data is banned."""
    raise ValueError(
        "دمج synthetic مع real في رقم واحد ممنوع (Addendum A4): التقرير لازم يفضل مقسوم"
    )


def main(argv: list[str]) -> int:
    if not argv:
        sys.stdout.write("usage: python corpus/metrics.py <records.json>\n")
        return 2
    records = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    sys.stdout.write(json.dumps(report(records), ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
