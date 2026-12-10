"""قيس قراءة ملف واحد: الوقت، عدد الصفوف، وأعلى ذاكرة وصلها البروسيس.

بيشتغل على ملف واحد في عملية لوحده، عشان قياس الذاكرة ما يتلوّثش بملف قبله.
مختلف عن ``scripts/bench_ingest.py`` اللي بيقيس المسار المتدفّق لملف CSV كبير
(عشر مليون صف) على Arrow، وعن ``scripts/bench_readers.py`` اللي بيقيس قارئات
ooxml/mail/structured/tabular: ده بيقيس ``omni.ingest.readers`` نفسه، اللي
المسار التحليلي بيستخدمه، على أي صيغة::

    python scripts/bench_workbook_read.py data.xlsx
    python scripts/bench_workbook_read.py data.csv --repeat 3

المخرج JSON على سطر واحد، فينفع يتحفظ ويتقارن بين نسختين من الكود.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

from omni.ingest.readers import read_text_sheet, read_workbook

TEXT_SUFFIXES = {".csv", ".tsv", ".txt"}


def peak_mib() -> float:
    """أعلى ذاكرة مقيمة وصلها البروسيس (Linux: كيلوبايت، macOS: بايت)."""
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / 1024 if sys.platform != "darwin" else usage / (1024 * 1024)


def read_once(path: Path) -> int:
    """اقرا الملف مرة، وارجع عدد الصفوف اللي وصلت."""
    if path.suffix.lower() in TEXT_SUFFIXES:
        sheet, _encoding = read_text_sheet(path)
        return len(sheet.rows)
    return sum(len(sheet.rows) for sheet in read_workbook(path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    path: Path = args.path
    before = peak_mib()
    started = time.perf_counter()
    rows = 0
    for _ in range(max(1, args.repeat)):
        rows = read_once(path)
    elapsed = time.perf_counter() - started
    print(
        json.dumps(
            {
                "file": path.name,
                "size_mb": round(path.stat().st_size / (1024 * 1024), 1),
                "seconds": round(elapsed / max(1, args.repeat), 3),
                "rows": rows,
                "peak_mib": round(peak_mib(), 1),
                "above_baseline_mib": round(peak_mib() - before, 1),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
