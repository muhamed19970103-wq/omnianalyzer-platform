"""Compare the Rust and Python similarity backends on the same work."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from omni.analysis.dedup import backend, fuzzy_matches, jaro_winkler, similarity

FIRST = ["محمد", "احمد", "أحمد", "مصطفى", "مصطفي", "فاطمة", "فاطمه", "سعيد", "سيد", "منى"]
LAST = ["حسنين", "شديد", "عبد الله", "عبدالله", "النيل", "النور", "حسن", "حسين", "كمال", "كامل"]


def names(count: int) -> list[str]:
    """A deterministic list of Arabic-looking names."""
    out = []
    for index in range(count):
        out.append(f"{FIRST[index % len(FIRST)]} {LAST[(index // 3) % len(LAST)]}")
    return out


def main() -> int:
    """Time both backends over the same pairs and compare their matches."""
    values = names(400)
    started = time.perf_counter()
    rust = fuzzy_matches(values, threshold=0.9)
    rust_seconds = time.perf_counter() - started
    started = time.perf_counter()
    python = fuzzy_matches(values, threshold=0.9, use_rust_pairs=False)
    python_seconds = time.perf_counter() - started

    pairs = len(values) * (len(values) - 1) // 2
    same = [(m.left, m.right, round(m.score, 9)) for m in rust] == [
        (m.left, m.right, round(m.score, 9)) for m in python
    ]
    sample = [
        ("محمد حسنين", "محمد شديد"),
        ("فاتورة رقم ١٢٣", "فاتورة رقم 123"),
        ("INV-2026-0042", "INV-2026-042"),
        ("شركة النيل للتجارة", "شركه النيل للتجار"),
    ]
    scores = [
        {
            "left": left,
            "right": right,
            "jaro_winkler": round(jaro_winkler(left, right), 6),
            "similarity": round(similarity(left, right), 6),
        }
        for left, right in sample
    ]
    report = {
        "backend": backend(),
        "values": len(values),
        "pairs": pairs,
        "matches": len(rust),
        "rust_seconds": round(rust_seconds, 4),
        "python_seconds": round(python_seconds, 4),
        "speedup": round(python_seconds / rust_seconds, 2) if rust_seconds else None,
        "identical_matches": same,
        "scores": scores,
    }
    print(
        f"{pairs} pairs: rust {rust_seconds:.3f}s, python {python_seconds:.3f}s, "
        f"speedup {report['speedup']}x, matches {len(rust)}, identical={same}"
    )
    for row in scores:
        print(row)
    Path("/tmp/phase7-dedup.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("written /tmp/phase7-dedup.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
