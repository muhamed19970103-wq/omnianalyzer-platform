"""How a performance number is allowed to enter the gate.

A wall-clock budget in a test is a gate that passes and fails with no line
changed: the same code measured 476 ms and 531 ms on the same machine in
consecutive runs. So no test here asserts an absolute millisecond budget.

Two things happen instead:

* the measured number is written to ``tests/perf/measurements.json`` with the
  date, the row count and the budget it is compared against in the report, so a
  claim like "under half a second" is backed by a recorded number rather than
  asserted;
* the gate asserts an order-of-magnitude ratio against a reference pass measured
  in the same run on the same machine: the work under test may not cost more
  than ``PERF_FACTOR`` times one plain pass over the same rows. A slow machine
  slows both sides, so the ratio holds; an algorithmic regression multiplies one
  side only, so the ratio breaks.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: How many reference passes the work under test may cost. Wide on purpose: this
#: catches an order-of-magnitude regression, not a ten-percent one.
PERF_FACTOR = 10.0

#: Where the recorded numbers live, next to the suite that measured them.
MEASUREMENTS = Path(__file__).with_name("perf") / "measurements.json"


def record_measurement(name: str, elapsed_ms: float, **details: Any) -> None:
    """Write one measured number where a report can quote it."""
    MEASUREMENTS.parent.mkdir(parents=True, exist_ok=True)
    kept: dict[str, Any] = {}
    if MEASUREMENTS.exists():
        kept = json.loads(MEASUREMENTS.read_text(encoding="utf-8"))
    kept[name] = {
        "elapsed_ms": round(elapsed_ms, 1),
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **details,
    }
    MEASUREMENTS.write_text(
        json.dumps(kept, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
