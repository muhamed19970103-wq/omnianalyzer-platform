"""Run one scripted task per persona and report pass/fail with the number it saw.

    PYTHONPATH=src python scripts/persona_tasks.py           # a table
    PYTHONPATH=src python scripts/persona_tasks.py --json    # the same as JSON

Exit code 1 when any criterion failed, so a scheduled run is a gate, not a note.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from omni.personas import run_all


def main(argv: list[str]) -> int:
    results = run_all()
    if "--json" in argv:
        print(json.dumps([result.as_payload() for result in results], ensure_ascii=False, indent=2))
    else:
        for result in results:
            mark = "عدّت " if result.passed else "فشلت"
            print(f"\n{mark} · {result.task.persona} · {result.task.title}")
            print(f"  العينة: {result.task.sample.project_id} {result.task.sample_note}".rstrip())
            print(f"  الزمن: {result.seconds:.3f}s")
            for criterion in result.criteria:
                state = "عدّى" if criterion.passed else "فشل"
                print(f"  [{state}] {criterion.name} — {criterion.detail}")
        failed = [criterion for result in results for criterion in result.failed]
        print(f"\n{len(results)} مهمة، {len(failed)} معيار فاشل")
    return 1 if any(not result.passed for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
