"""Every render must release its matplotlib figure."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pytest
from tests.factories import chart_spec

from omni.viz import export


def chart_rows() -> list[dict[str, object]]:
    """Rows for the factory chart, which encodes month and total."""
    return [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]


def test_fifty_renders_leave_no_figure_open(tmp_path: Path) -> None:
    """A session draws many charts; none may stay registered with pyplot."""
    for index in range(50):
        export.export_chart(chart_spec(), chart_rows(), tmp_path / f"chart-{index}.png")
    assert plt.get_fignums() == []


def test_a_render_that_raises_leaves_no_figure_open(tmp_path: Path) -> None:
    """A chart that fails mid-draw must not keep its figure for the process."""
    broken = [{"month": month, "total": "not a number"} for month in ("يناير", "فبراير")]
    for index in range(25):
        with pytest.raises(Exception):  # noqa: B017, PT011 - any failure proves the point
            export.export_chart(chart_spec(), broken, tmp_path / f"bad-{index}.png")
    assert plt.get_fignums() == []
