"""Wire the visualization engine into a report, so the hook is not a gap.

The report already declares a figure hook with a chart id and a spec path. This
module fills it: it draws the chart, writes the spec next to the drawing, and
returns the report's ``Figure`` carrying both, so a reader of the PDF sees the
picture and an auditor can open the spec that produced it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from omni.reporting.model import Figure
from omni.viz.render import render

__all__ = ["figure_for"]


def figure_for(
    spec: Any,
    rows: Any,
    out_dir: str | Path,
    *,
    caption_ar: str | None = None,
    caption_en: str | None = None,
    size: tuple[float, float] = (8.0, 4.5),
    dpi: int = 144,
) -> Figure:
    """Draw a chart and return the report figure that points at it."""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / f"{spec.chart_id}.png"
    render(spec, rows, image, fmt="png", size=size, dpi=dpi)
    spec_file = directory / f"{spec.chart_id}.json"
    spec_file.write_text(
        json.dumps(spec.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return Figure(
        chart_id=spec.chart_id,
        spec_path=str(spec_file),
        caption_ar=caption_ar or spec.title_ar,
        caption_en=caption_en or spec.title_en,
        image_path=str(image),
        alt_ar=spec.title_ar,
        alt_en=spec.title_en,
    )
