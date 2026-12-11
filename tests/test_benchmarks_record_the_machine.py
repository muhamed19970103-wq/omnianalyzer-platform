"""Every benchmark result carries the machine it was measured on, disk included.

A timing without the machine is not a result. The disk was the one fact missing:
a run that spills to disk is not the same run on a full disk as on an empty one.
"""

from __future__ import annotations

import pytest

pytest.importorskip("duckdb")
# `resource` is POSIX-only, and `benchmarks.run` imports it inside the function that
# needs it. This test reads the machine line, which carries the peak RSS on POSIX
# only, so it is skipped on Windows by name and with a reason rather than quietly.
pytest.importorskip(
    "resource", reason="peak RSS comes from resource.getrusage, which is POSIX-only"
)

from benchmarks.run import machine


def test_the_machine_line_carries_the_disk() -> None:
    """القرص مكتوب: إجمالي ومتاح، والمتاح مش أكبر من الإجمالي."""
    facts = machine()
    assert facts["disk_total_mb"] > 0
    assert facts["disk_free_mb"] >= 0
    assert facts["disk_free_mb"] <= facts["disk_total_mb"]


def test_the_machine_line_still_carries_what_it_used_to() -> None:
    """الحقول القديمة ما اتشالتش: المعالج والذاكرة والنظام والوقت."""
    facts = machine()
    for key in ("python", "platform", "machine", "cpu_count", "memory_mb", "time"):
        assert key in facts
    assert facts["memory_mb"] > 0
    assert facts["cpu_count"] >= 1
