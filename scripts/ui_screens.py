"""Render the desktop screens to PNG without a display, for visual review."""

from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import duckdb

from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, NodeKind
from omni.ui.app import apply_theme, create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.viz.aggregate import register_parquet

OUT = Path("/downloads")


def sample_frame() -> Any:
    """Forty rows the designer can chart."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {
            "المنطقة": [f"منطقة {index % 4 + 1}" for index in range(40)],
            "المبلغ": rng.integers(5_000, 90_000, 40).astype(float),
            "العدد": rng.integers(1, 30, 40),
        }
    )


def sample_graph() -> LineageGraph:
    """The pipeline the screens show: source, two operations, one chart."""
    now = dt.datetime.now(dt.UTC)
    graph = LineageGraph()
    for node in (
        LineageNode(
            node_id="src",
            kind=NodeKind.SOURCE,
            label="مبيعات 10 ملايين صف",
            content_hash="a" * 64,
            created_at=now,
            engine_version="0.12.0",
            attributes={"rows": "10000000"},
        ),
        LineageNode(
            node_id="clean",
            kind=NodeKind.OPERATION,
            label="تنظيف وتصفية",
            created_at=now,
            engine_version="0.12.0",
            attributes={"sql": "WHERE v > 0"},
        ),
        LineageNode(
            node_id="agg",
            kind=NodeKind.OPERATION,
            label="تجميع حسب المنطقة",
            created_at=now,
            engine_version="0.12.0",
            attributes={"sql": "GROUP BY region"},
        ),
        LineageNode(
            node_id="chart",
            kind=NodeKind.CHART,
            label="لوحة المبيعات",
            created_at=now,
            engine_version="0.12.0",
        ),
    ):
        graph.add_node(node)
    for edge in (
        LineageEdge(edge_id="e1", from_node="src", to_node="clean", role=EdgeRole.INPUT),
        LineageEdge(edge_id="e2", from_node="clean", to_node="agg", role=EdgeRole.INPUT),
        LineageEdge(edge_id="e3", from_node="agg", to_node="chart", role=EdgeRole.OUTPUT),
    ):
        graph.add_edge(edge)
    return graph


FIXTURE = Path("/tmp/viz-10m.parquet")


def main() -> None:  # noqa: PLR0915 - one straight line per screen
    """Write one image per theme, plus the grid at its last row."""
    connection = duckdb.connect()
    register_parquet(connection, FIXTURE, "src")
    model = DuckTableModel(connection, "src")
    app = create_app()
    for theme in ("light", "dark"):
        apply_theme(app, theme)
        window = main_window(
            model,
            dataset_label="مبيعات 10 ملايين صف",
            theme_name=theme,
            graph=sample_graph(),
            frame=sample_frame(),
            with_shell=False,
        )
        window.resize(1280, 780)
        window.show()
        app.processEvents()
        target = OUT / f"p13-main-{theme}.png"
        window.grab().save(str(target))
        print(theme, target.stat().st_size, window.status_text())
        if theme == "light":
            window.resize(1600, 860)
            window.tabs.setCurrentIndex(1)
            window.pipeline.select_node("agg")
            app.processEvents()
            pipeline_shot = OUT / "p13-pipeline-app.png"
            window.grab().save(str(pipeline_shot))
            print("pipeline", pipeline_shot.stat().st_size, window.pipeline.current_node_id)
            window.resize(1600, 1620)
            window.tabs.setCurrentIndex(2)
            from omni.viz.models import MarkType

            canvas = window.designer.canvas
            canvas.add_widget(MarkType.COLUMN, "العمود", span=4)
            canvas.add_widget(MarkType.BAR, "الشريط", span=4)
            canvas.add_widget(MarkType.LINE, "الخط", span=4)
            canvas.add_widget(MarkType.AREA, "المساحة", span=6)
            window.designer.inspector.value.setCurrentText("منطقة 1")
            window.designer.inspector.show_rows()
            panel = window.designer
            panel.filters.add_parameter()
            from PySide6.QtWidgets import QTableWidgetItem

            panel.filters.parameter_table.setItem(0, 1, QTableWidgetItem("20000"))
            panel.canvas.select(panel.canvas.widgets[0])
            found = panel.highlight_source("منطقة 1")
            print("highlight", found is not None, found[1] if found else None)
            app.processEvents()
            window.source_image.grab().save(str(OUT / "p13-highlight.png"))
            if found is not None:
                from omni.ui.inspector import highlight_pixmap

                highlight_pixmap(str(found[0]), found[1]).save(str(OUT / "p13-highlight-box.png"))
            app.processEvents()
            table = window.designer.inspector.table
            visible = table.viewport().height() // max(1, table.rowHeight(0))
            print(
                "table rows",
                table.rowCount(),
                "viewport",
                table.viewport().height(),
                "rowHeight",
                table.rowHeight(0),
                "fully visible",
                min(visible, table.rowCount()),
            )
            table.grab().save(str(OUT / "p13-inspector-table.png"))
            app.processEvents()
            design_shot = OUT / "p13-designer-app.png"
            window.grab().save(str(design_shot))
            print("designer", design_shot.stat().st_size, len(window.designer.canvas.widgets))
            if window.designer_scroll is not None:
                bar = window.designer_scroll.verticalScrollBar()
                print("designer scroll range", bar.minimum(), bar.maximum())
                app.processEvents()
                inspector_shot = OUT / "p13-inspector-app.png"
                window.grab().save(str(inspector_shot))
                print(
                    "inspector",
                    inspector_shot.stat().st_size,
                    window.designer.inspector.table.rowCount(),
                )
            window.tabs.setCurrentIndex(0)
            window.go_to_last_row()
            app.processEvents()
            last = OUT / "p13-main-lastrow.png"
            window.grab().save(str(last))
            print("lastrow", last.stat().st_size, window.cell_label.text())
        window.close()


if __name__ == "__main__":
    main()
