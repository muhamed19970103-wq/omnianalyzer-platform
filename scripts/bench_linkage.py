"""Record-linkage precision and recall on the published FEBRL4 benchmark.

FEBRL4 is the fourth of the FEBRL synthetic record-linkage datasets: 5,000
records in each of two files, with 5,000 known links between them. The truth set
comes from the generator, not from a human review, and the numbers here are
measured against it. The same data is also run through the `recordlinkage`
library so the two results sit side by side.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from omni.analysis.linkage import FieldRule, evaluate, link

RULES = [
    FieldRule("given_name", "jaro_winkler", 1.0),
    FieldRule("surname", "jaro_winkler", 1.5),
    FieldRule("address_1", "jaro_winkler", 1.0),
    FieldRule("suburb", "jaro_winkler", 0.5),
    FieldRule("postcode", "exact", 1.0),
    FieldRule("date_of_birth", "date", 1.5),
    FieldRule("soc_sec_id", "exact", 1.5),
]


def records(frame: object) -> list[dict[str, object]]:
    """The frame as plain dicts with the record id kept as `id`."""
    out: list[dict[str, object]] = []
    for label, row in frame.iterrows():  # type: ignore[attr-defined]
        record = dict(row.items())
        record["id"] = str(label)
        out.append(record)
    return out


def main() -> int:
    """Measure both engines on the same benchmark and write the numbers."""
    from recordlinkage.datasets import load_febrl4

    left_frame, right_frame, links = load_febrl4(return_links=True)
    left = records(left_frame)
    right = records(right_frame)
    truth = [(str(a), str(b)) for a, b in links]

    results: dict[str, object] = {
        "dataset": "FEBRL4 (published, synthetic): 5000 + 5000 records, 5000 known links",
        "left": len(left),
        "right": len(right),
        "truth": len(truth),
        "runs": [],
    }

    for block_fields, block_length in (
        (["surname"], 3),
        (["surname", "given_name"], 3),
        (["surname", "postcode"], 3),
    ):
        started = time.perf_counter()
        report = link(
            left, right, RULES, block_on=block_fields, threshold=0.6, block_length=block_length
        )
        elapsed = time.perf_counter() - started
        predicted = [(match.left_id, match.right_id) for match in report.matches]
        scores = evaluate(predicted, truth)
        row = {
            "block_on": block_fields,
            "block_length": block_length,
            "blocks": report.blocks,
            "candidate_pairs": report.candidate_pairs,
            "seconds": round(elapsed, 3),
            **scores,
        }
        results["runs"].append(row)  # type: ignore[attr-defined]
        print(
            f"block {block_fields} len {block_length}: candidates {report.candidate_pairs}, "
            f"precision {scores['precision']}, recall {scores['recall']}, f1 {scores['f1']}, "
            f"{elapsed:.2f}s"
        )

    best = max(results["runs"], key=lambda row: row["f1"])  # type: ignore[index]
    for threshold in (0.5, 0.6, 0.7, 0.8, 0.9):
        report = link(
            left,
            right,
            RULES,
            block_on=best["block_on"],
            threshold=threshold,
            block_length=best["block_length"],
        )
        scores = evaluate([(m.left_id, m.right_id) for m in report.matches], truth)
        print(f"threshold {threshold}: {scores}")
        results.setdefault("thresholds", []).append(  # type: ignore[attr-defined]
            {"threshold": threshold, **scores}
        )

    from recordlinkage import Compare, Index

    started = time.perf_counter()
    indexer = Index()
    indexer.block("surname")
    candidates = indexer.index(left_frame, right_frame)
    compare = Compare()
    compare.string("given_name", "given_name", method="jarowinkler")
    compare.string("surname", "surname", method="jarowinkler")
    compare.exact("postcode", "postcode")
    compare.exact("date_of_birth", "date_of_birth")
    features = compare.compute(candidates, left_frame, right_frame)
    reference_matches = features[features.sum(axis=1) >= 2.5].index
    reference_seconds = time.perf_counter() - started
    reference = evaluate([(str(a), str(b)) for a, b in reference_matches], truth)
    results["recordlinkage_reference"] = {**reference, "seconds": round(reference_seconds, 3)}
    print(f"recordlinkage library: {reference} in {reference_seconds:.2f}s")

    Path("/tmp/phase7-linkage.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("written /tmp/phase7-linkage.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
