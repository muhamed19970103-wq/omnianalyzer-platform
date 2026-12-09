"""Build the sample dashboard used for the visual and delivery checks."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
from PIL import Image

from omni.viz import export
from omni.viz.dashboard import WidgetKind
from omni.viz.templates import DatasetContract, build

OUT = Path("/downloads")
COLUMNS = (
    "finding_type",
    "severity",
    "amount",
    "period",
    "declared",
    "assessed",
    "difference",
    "line_item",
    "current",
    "prior",
    "revenue",
    "target",
    "sample",
    "measurement",
    "feature",
    "value",
)


def frame() -> pd.DataFrame:
    """Forty findings, deterministic."""
    kinds = ["نقص مستندات", "خطأ تسجيل", "تأخر سداد", "تجاوز صلاحية"]
    severity = ["عالية", "متوسطة", "منخفضة"]
    rows = [
        {
            "finding_type": kinds[index % 4],
            "severity": severity[index % 3],
            "amount": 12_000.0 + index * 1_750,
            "period": f"2026-{index % 12 + 1:02d}",
            "declared": 50_000.0 + index * 120,
            "assessed": 52_000.0 + index * 130,
            "difference": 2_000.0 + index,
            "line_item": ["إيراد", "تكلفة", "أصل", "التزام"][index % 4],
            "current": 90_000.0 + index * 50,
            "prior": 80_000.0 + index * 40,
            "revenue": 150_000.0 + index * 300,
            "target": 160_000.0,
            "sample": f"S{index % 10}",
            "measurement": 12.0 + (index % 7) * 0.3,
            "feature": ["f1", "f2", "f3", "f4"][index % 4],
            "value": 3.5 + index * 0.1,
        }
        for index in range(40)
    ]
    return pd.DataFrame(rows)


def main() -> None:
    """Write the dashboard page, its widget images and one preview sheet."""
    data = frame()
    dashboard = build(
        "audit_overview", DatasetContract("dataset:audit", "a" * 64, COLUMNS, len(data))
    )
    widget_frames: dict[str, object] = {}
    for widget in dashboard.widgets:
        if widget.kind is WidgetKind.CHART and widget.spec is not None:
            fields = {ref.field for ref in widget.spec.encoding.values()}
            widget_frames[widget.widget_id] = data[list(fields)]
        elif widget.kind is WidgetKind.KPI:
            widget_frames[widget.widget_id] = f"{data['amount'].sum():,.2f}"
    page = export.export_dashboard_html(
        dashboard, widget_frames, OUT / "phase12-dashboard.html", source_rows=data.head(12)
    )
    images = {
        widget.widget_id: export.export_chart(
            widget.spec,
            widget_frames[widget.widget_id],
            OUT / f"phase12-{widget.widget_id}.png",
            size=(6.0, 3.6),
        )
        for widget in dashboard.widgets
        if widget.kind is WidgetKind.CHART and widget.spec is not None
    }
    panels = [Image.open(path).convert("RGB") for path in images.values()]
    width = max(panel.width for panel in panels)
    height = sum(panel.height for panel in panels)
    sheet = Image.new("RGB", (width, height), "white")
    offset = 0
    for panel in panels:
        sheet.paste(panel, (0, offset))
        offset += panel.height
    preview = OUT / "phase12-dashboard-preview.png"
    sheet.save(preview)
    print(f"page={page.stat().st_size} widgets={len(images)} preview={preview.stat().st_size}")


if __name__ == "__main__":
    main()
