"""The dashboard model and the cross-filter engine."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from tests.factories import chart_spec

from omni.viz.aggregate import register_parquet
from omni.viz.crossfilter import CrossFilterEngine
from omni.viz.dashboard import (
    Bookmark,
    Dashboard,
    DrillThrough,
    FilterControl,
    LayoutItem,
    Parameter,
    Selection,
    Widget,
    WidgetKind,
)

FAKE_SHA = "a" * 64


def small_frame(rows: int = 1000) -> pd.DataFrame:
    """A frame small enough to check the engine against pandas."""
    rng = np.random.default_rng(3)
    return pd.DataFrame(
        {
            "region": rng.integers(0, 3, rows).astype("int64"),
            "x": rng.normal(0, 1, rows),
            "y": rng.normal(0, 1, rows),
            "v": rng.random(rows),
        }
    )


def engine(frame: pd.DataFrame) -> CrossFilterEngine:
    """An engine over an in-memory frame."""
    connection = duckdb.connect()
    connection.register("src", frame)
    return CrossFilterEngine(connection)


def widget(widget_id: str, kind: WidgetKind = WidgetKind.CHART) -> Widget:
    """One tile of the right kind."""
    if kind is WidgetKind.CHART:
        spec = chart_spec(data=chart_spec().data.model_copy(update={"dataset_hash": FAKE_SHA}))
        return Widget(widget_id=widget_id, kind=kind, title_ar="رسم", title_en="chart", spec=spec)
    if kind is WidgetKind.KPI:
        return Widget(
            widget_id=widget_id, kind=kind, title_ar="مؤشر", title_en="kpi", measure="sum(v)"
        )
    return Widget(widget_id=widget_id, kind=kind, title_ar="نص", title_en="text", text_ar="ملاحظة")


def dashboard(**overrides: object) -> Dashboard:
    """A two-widget dashboard on a valid grid."""
    payload: dict[str, object] = {
        "dashboard_id": "dash-1",
        "title_ar": "لوحة",
        "title_en": "board",
        "widgets": [widget("w1"), widget("w2", WidgetKind.KPI)],
        "layout": [
            LayoutItem(widget_id="w1", column=0, row=0, width=6, height=8),
            LayoutItem(widget_id="w2", column=6, row=0, width=6, height=8),
        ],
        "filters": [
            FilterControl(
                field="region",
                kind="select",
                label_ar="المنطقة",
                label_en="Region",
                widget_ids=["w1"],
            )
        ],
        "parameters": [Parameter(name="year", default="2026", label_ar="السنة", label_en="Year")],
        "bookmarks": [Bookmark(name="الافتراضي", selections={"region": ["1"]})],
        "dataset_id": "dataset:sales",
        "dataset_hash": FAKE_SHA,
    }
    payload.update(overrides)
    return Dashboard(**payload)


def test_dashboard_hashes_stably() -> None:
    assert dashboard().content_hash == dashboard().content_hash


def test_layout_must_cover_every_widget() -> None:
    with pytest.raises(ValidationError, match="layout does not match widgets"):
        dashboard(layout=[LayoutItem(widget_id="w1", column=0, row=0, width=6, height=8)])


def test_overlapping_widgets_are_rejected() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        dashboard(
            layout=[
                LayoutItem(widget_id="w1", column=0, row=0, width=6, height=8),
                LayoutItem(widget_id="w2", column=3, row=4, width=6, height=8),
            ]
        )


def test_widget_outside_the_grid_is_rejected() -> None:
    with pytest.raises(ValidationError, match="past the last grid column"):
        LayoutItem(widget_id="w1", column=9, row=0, width=6, height=4)


def test_filter_must_target_a_real_widget() -> None:
    with pytest.raises(ValidationError, match="unknown widget"):
        dashboard(
            filters=[
                FilterControl(
                    field="region",
                    label_ar="المنطقة",
                    label_en="Region",
                    widget_ids=["ghost"],
                )
            ]
        )


def test_drill_through_must_target_a_real_widget() -> None:
    broken = Widget(
        widget_id="w2",
        kind=WidgetKind.KPI,
        title_ar="مؤشر",
        title_en="kpi",
        measure="sum(v)",
        drill_through=DrillThrough(
            target_widget_id="ghost",
            mapping={"region": "region"},
            label_ar="تفصيل",
            label_en="drill",
        ),
    )
    with pytest.raises(ValidationError, match="drills into unknown widget"):
        dashboard(widgets=[widget("w1"), broken])


def test_widget_must_chart_the_dashboard_dataset() -> None:
    other = widget("w2")
    assert other.spec is not None
    other_data = other.spec.data.model_copy(update={"dataset_hash": "b" * 64})
    other_spec = other.spec.model_copy(update={"data": other_data})
    mismatched = other.model_copy(update={"spec": other_spec})
    with pytest.raises(ValidationError, match="different dataset"):
        dashboard(widgets=[widget("w1"), mismatched])


def test_selection_must_filter_something() -> None:
    with pytest.raises(ValidationError, match="filters nothing"):
        Selection(field="region")


def test_counts_match_pandas() -> None:
    frame = small_frame()
    engine_under_test = engine(frame)
    selection = Selection(field="region", values=("1",))
    expected = int((frame["region"] == 1).sum())
    assert engine_under_test.count([selection]) == expected


def test_range_selection_matches_pandas() -> None:
    frame = small_frame()
    engine_under_test = engine(frame)
    selection = Selection(field="v", low=0.2, high=0.6)
    expected = int(frame["v"].between(0.2, 0.6).sum())
    assert engine_under_test.count([selection]) == expected


def test_excluding_the_clicked_field_keeps_every_category() -> None:
    frame = small_frame()
    engine_under_test = engine(frame)
    selection = Selection(field="region", values=("1",))
    kept = engine_under_test.group_counts("region", [selection], exclude_field="region")
    filtered = engine_under_test.group_counts("region", [selection])
    assert len(kept) == 3
    assert len(filtered) == 1


def test_click_through_returns_the_source_rows() -> None:
    frame = small_frame()
    engine_under_test = engine(frame)
    selection = Selection(field="region", values=("2",))
    rows = engine_under_test.rows([selection], limit=5000, columns=["region", "v"])
    assert len(rows) == int((frame["region"] == 2).sum())
    assert set(rows["region"].unique()) == {2}
    assert rows["v"].sum() == pytest.approx(float(frame.loc[frame["region"] == 2, "v"].sum()))


def test_refresh_agrees_with_pandas() -> None:
    frame = small_frame()
    engine_under_test = engine(frame)
    selection = Selection(field="region", values=("0",))
    frames, timing = engine_under_test.refresh([selection])
    filtered = frame[frame["region"] == 0]
    assert frames.rows == len(filtered)
    assert frames.total == pytest.approx(float(filtered["v"].sum()))
    assert int(frames.bins["n"].sum()) == len(filtered)
    assert timing.rows_out == len(filtered)


#: A gate is a ratio, not a deadline: the refresh is measured against one full
#: scan of the same ten million rows, taken in the same process. Measured on the
#: build machine: refresh 464-466 ms against a 100-117 ms scan, so 4.6 scans;
#: ten leaves the headroom of a slower machine without hiding a regression. The
#: assurance gate became a ratio by decision of the assurance engineer (Dec 2026),
#: because an absolute 500 ms gave 7% of headroom on the machine it was measured on.
SCAN_MULTIPLE = 10.0


@pytest.mark.slow
def test_ten_million_row_refresh_costs_a_few_scans_of_the_same_rows() -> None:
    """A four-widget refresh reads the source a handful of times, not ten."""
    parquet = Path(tempfile.gettempdir()) / "viz-10m.parquet"
    if not parquet.exists():
        pytest.skip("the ten-million-row fixture is not built on this machine")
    connection = duckdb.connect()
    register_parquet(connection, parquet)
    engine_under_test = CrossFilterEngine(connection)
    scan_ms = min(_scan_ms(connection) for _ in range(3))
    frames, timing = engine_under_test.refresh([Selection(field="region", values=("2",))])
    assert frames.rows > 0
    assert timing.elapsed_ms <= SCAN_MULTIPLE * scan_ms, (
        f"refresh took {timing.elapsed_ms / scan_ms:.1f} scans "
        f"({timing.elapsed_ms:.0f} ms against a {scan_ms:.0f} ms scan) on 10M rows"
    )


def _scan_ms(connection: duckdb.DuckDBPyConnection) -> float:
    """One full pass over the same rows: the baseline a refresh is a multiple of."""
    started = time.perf_counter()
    connection.execute("SELECT sum(v) FROM src").fetchone()
    return (time.perf_counter() - started) * 1000.0
