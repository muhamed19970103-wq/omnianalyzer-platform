"""The eight marks that had no renderer, each drawn and checked.

The renderer used to refuse treemap, sunburst, sankey, network, map, radar,
calendar heatmap and bullet by name. These tests are the proof that each one now
draws from the rows it was given: the mark count, the values that reached the
integrity line, and the pixels on the page.

Every test names the mark it covers, so a failure says which chart broke.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import pytest
from PIL import Image
from tests.factories import FAKE_SHA, chart_spec

from omni.viz import marks_extra, render
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import SUPPORTED_MARKS, RenderError

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from omni.format.numbers import numerals, set_numerals

#: Colours a caller would hand a drawer after resolving the design tokens.
_PALETTE = ("#1F77B4", "#D55E00", "#117733", "#CC6677", "#882255", "#44AA99")

NEW_MARKS = (
    MarkType.TREEMAP,
    MarkType.SUNBURST,
    MarkType.SANKEY,
    MarkType.NETWORK,
    MarkType.MAP,
    MarkType.RADAR,
    MarkType.CALENDAR_HEATMAP,
    MarkType.BULLET,
)


def _field(field: str, dtype: str) -> FieldRef:
    return FieldRef(field=field, dtype=dtype)


def _spec(
    mark: MarkType, encoding: dict[Channel, FieldRef], columns: list[str], rows: int
) -> ChartSpec:
    return chart_spec(
        mark=mark,
        encoding=encoding,
        axes=[],
        data=DataRef(
            dataset_id="dataset:x",
            dataset_hash=FAKE_SHA,
            row_count=rows,
            columns=columns,
        ),
    )


def _ink(path: Path) -> float:
    """The share of pixels that are not the page background."""
    image = np.asarray(Image.open(path).convert("L"), dtype=float)
    return float((image < 250).mean())


def test_every_new_mark_is_supported_and_none_is_refused_for_a_missing_renderer() -> None:
    assert set(NEW_MARKS) <= set(SUPPORTED_MARKS)


def test_treemap_areas_follow_the_measure_in_descending_order(tmp_path: Path) -> None:
    rows = [
        {"cat": name, "val": value}
        for name, value in (("أ", 120.0), ("ب", 80.0), ("ج", 50.0), ("د", 25.0), ("و", 12.0))
    ]
    spec = _spec(
        MarkType.TREEMAP,
        {Channel.COLOR: _field("cat", "text"), Channel.SIZE: _field("val", "money")},
        ["cat", "val"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "treemap.png", strict=False)

    assert result.marks_drawn == 5
    assert list(result.values) == [120.0, 80.0, 50.0, 25.0, 12.0]
    assert _ink(result.path) > 0.3


def test_treemap_refuses_a_negative_area(tmp_path: Path) -> None:
    rows = [{"cat": "أ", "val": 10.0}, {"cat": "ب", "val": -5.0}]
    spec = _spec(
        MarkType.TREEMAP,
        {Channel.COLOR: _field("cat", "text"), Channel.SIZE: _field("val", "money")},
        ["cat", "val"],
        len(rows),
    )
    with pytest.raises(RenderError, match="negative area"):
        render.render(spec, rows, tmp_path / "bad.png", strict=False)


def test_sunburst_draws_a_wedge_per_node_and_sums_each_parent(tmp_path: Path) -> None:
    rows = [
        {"path": "مبيعات/قاهرة", "val": 120.0},
        {"path": "مبيعات/جيزة", "val": 80.0},
        {"path": "مشتريات/قاهرة", "val": 60.0},
    ]
    spec = _spec(
        MarkType.SUNBURST,
        {Channel.COLOR: _field("path", "text"), Channel.SIZE: _field("val", "money")},
        ["path", "val"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "sunburst.png", strict=False)

    # three leaves plus two parents: the root level holds two, the child level three
    assert result.marks_drawn == 5
    assert sorted(result.values) == [60.0, 60.0, 80.0, 120.0, 200.0]
    assert _ink(result.path) > 0.05


def test_sankey_ribbon_widths_follow_the_flows(tmp_path: Path) -> None:
    rows = [
        {"edge": "خزينة→بنك", "val": 100.0},
        {"edge": "خزينة→مورد", "val": 60.0},
        {"edge": "بنك→مورد", "val": 40.0},
    ]
    spec = _spec(
        MarkType.SANKEY,
        {Channel.DETAIL: _field("edge", "text"), Channel.SIZE: _field("val", "money")},
        ["edge", "val"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "sankey.png", strict=False)

    assert result.marks_drawn == 3
    assert list(result.values) == [100.0, 60.0, 40.0]
    assert _ink(result.path) > 0.05


def test_sankey_refuses_an_edge_that_names_only_one_end(tmp_path: Path) -> None:
    rows = [{"edge": "خزينة", "val": 100.0}]
    spec = _spec(
        MarkType.SANKEY,
        {Channel.DETAIL: _field("edge", "text"), Channel.SIZE: _field("val", "money")},
        ["edge", "val"],
        len(rows),
    )
    with pytest.raises(RenderError, match="source→target"):
        render.render(spec, rows, tmp_path / "bad.png", strict=False)


def test_network_layout_is_the_same_picture_every_time(tmp_path: Path) -> None:
    rows = [
        {"edge": "أ→ب", "val": 5.0},
        {"edge": "ب→ج", "val": 3.0},
        {"edge": "ج→أ", "val": 2.0},
        {"edge": "أ→ج", "val": 1.0},
    ]
    spec = _spec(
        MarkType.NETWORK,
        {Channel.DETAIL: _field("edge", "text"), Channel.SIZE: _field("val", "money")},
        ["edge", "val"],
        len(rows),
    )
    first = render.render(spec, rows, tmp_path / "a.png", strict=False)
    second = render.render(spec, rows, tmp_path / "b.png", strict=False)

    assert first.marks_drawn == 4
    assert list(first.values) == [5.0, 3.0, 2.0, 1.0]
    assert first.path.read_bytes() == second.path.read_bytes()
    assert _ink(first.path) > 0.01


def test_map_projects_the_coordinates_it_was_given(tmp_path: Path) -> None:
    rows = [{"at": "30.04,31.24"}, {"at": "24.71,46.68"}, {"at": "25.20,55.27"}]
    spec = _spec(MarkType.MAP, {Channel.GEO: _field("at", "text")}, ["at"], len(rows))
    result = render.render(spec, rows, tmp_path / "map.png", strict=False)

    assert result.marks_drawn == 3
    assert list(result.values) == [30.04, 24.71, 25.2]
    assert _ink(result.path) > 0.015


def test_map_refuses_a_coordinate_off_the_globe(tmp_path: Path) -> None:
    rows = [{"at": "120.0,31.24"}]
    spec = _spec(MarkType.MAP, {Channel.GEO: _field("at", "text")}, ["at"], len(rows))
    with pytest.raises(RenderError, match="latitudes within 90"):
        render.render(spec, rows, tmp_path / "bad.png", strict=False)


def test_radar_needs_three_axes_and_draws_one_polygon_per_series(tmp_path: Path) -> None:
    rows = [
        {"axis": axis, "val": value, "series": series}
        for series, values in (("2025", (8.0, 6.0, 7.0, 9.0)), ("2026", (7.0, 8.0, 6.5, 8.5)))
        for axis, value in zip(("جودة", "سرعة", "تكلفة", "دقة"), values, strict=True)
    ]
    spec = _spec(
        MarkType.RADAR,
        {
            Channel.X: _field("axis", "text"),
            Channel.Y: _field("val", "money"),
            Channel.COLOR: _field("series", "text"),
        },
        ["axis", "val", "series"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "radar.png", strict=False)

    assert result.marks_drawn == 2
    assert len(result.values) == 8
    assert _ink(result.path) > 0.02

    thin = rows[:2]
    thin_spec = _spec(
        MarkType.RADAR,
        {Channel.X: _field("axis", "text"), Channel.Y: _field("val", "money")},
        ["axis", "val"],
        len(thin),
    )
    with pytest.raises(RenderError, match="at least three axes"):
        render.render(thin_spec, thin, tmp_path / "thin.png", strict=False)


def test_calendar_heatmap_draws_one_cell_per_day(tmp_path: Path) -> None:
    rows = [{"day": f"2026-11-{day:02d}", "val": float(day * 3)} for day in range(1, 31)]
    spec = _spec(
        MarkType.CALENDAR_HEATMAP,
        {Channel.X: _field("day", "date"), Channel.COLOR: _field("val", "money")},
        ["day", "val"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "calendar.png", strict=False)

    assert result.marks_drawn == 30
    assert result.values[0] == 3.0
    assert _ink(result.path) > 0.02


def test_bullet_draws_actual_against_a_target(tmp_path: Path) -> None:
    rows = [{"kpi": "إيراد", "val": 90.0}, {"kpi": "هامش", "val": 35.0}]
    spec = _spec(
        MarkType.BULLET,
        {Channel.X: _field("kpi", "text"), Channel.Y: _field("val", "money")},
        ["kpi", "val"],
        len(rows),
    )
    result = render.render(spec, rows, tmp_path / "bullet.png", strict=False)

    assert result.marks_drawn == 2
    assert list(result.values) == [90.0, 35.0]
    assert _ink(result.path) > 0.02


def test_network_pulls_connected_nodes_closer_than_unconnected_ones() -> None:
    """Edges have to attract, not just repel: a connected group must cluster."""
    # Two triangles joined by one bridge, so a correct force model puts each
    # triangle's members near each other and the bridge across the gap.
    sources = ["أ", "ب", "ج", "د", "هـ", "و", "ج"]
    targets = ["ب", "ج", "أ", "هـ", "و", "د", "د"]
    weights = [5.0, 4.0, 4.0, 5.0, 4.0, 4.0, 1.0]
    layout = marks_extra.network_layout(sources, targets, weights)

    edges = {(min(a, b), max(a, b)) for a, b in zip(sources, targets, strict=True)}
    names = sorted(layout)
    paired = [
        float(np.linalg.norm(layout[a] - layout[b]))
        for a in names
        for b in names
        if a < b and (a, b) in edges
    ]
    unpaired = [
        float(np.linalg.norm(layout[a] - layout[b]))
        for a in names
        for b in names
        if a < b and (a, b) not in edges
    ]
    assert len(paired) == len(edges)
    assert unpaired
    assert float(np.mean(paired)) < float(np.mean(unpaired))


def test_treemap_names_every_cell_that_has_room_for_the_name() -> None:
    """A cell wide enough for its name gets it; a share alone is the fallback."""
    rows = [
        {"cat": "إيجار", "val": 420.0},
        {"cat": "رواتب", "val": 380.0},
        {"cat": "تسويق", "val": 150.0},
        {"cat": "صيانة", "val": 90.0},
        {"cat": "نقل", "val": 60.0},
        {"cat": "أخرى", "val": 40.0},
    ]
    spec = _spec(
        MarkType.TREEMAP,
        {Channel.COLOR: _field("cat", "text"), Channel.SIZE: _field("val", "money")},
        ["cat", "val"],
        len(rows),
    )
    figure = plt.figure(figsize=(10.0, 5.6))
    axes = figure.add_subplot(111)
    marks_extra.draw_treemap(axes, pd.DataFrame(rows), spec, _PALETTE)

    drawn = " ".join(text.get_text() for text in axes.texts)
    for row in rows:
        assert row["cat"] in drawn
    plt.close(figure)


def test_marks_use_light_ink_on_a_dark_background() -> None:
    """A label painted near-black on a dark page is an unreadable chart."""
    rows = [{"cat": "إيجار", "val": 420.0}, {"cat": "رواتب", "val": 380.0}]
    spec = _spec(
        MarkType.TREEMAP,
        {Channel.COLOR: _field("cat", "text"), Channel.SIZE: _field("val", "money")},
        ["cat", "val"],
        len(rows),
    )
    # The page colour the renderer paints for dark mode.
    dark_page = "#101418"
    figure = plt.figure(figsize=(6.0, 3.4))
    figure.set_facecolor(dark_page)
    axes = figure.add_subplot(111)
    axes.set_facecolor(dark_page)
    marks_extra.draw_treemap(axes, pd.DataFrame(rows), spec, _PALETTE)

    inks = {text.get_color() for text in axes.texts}
    assert inks == {marks_extra.DARK_INK}
    plt.close(figure)


def test_a_tiny_treemap_cell_is_not_labelled_zero() -> None:
    """خلية فيها فلوس مش تتكتب «0%»: التقريب مش مسموح يطلّع صفر لقيمة موجبة.

    العيب المقاس: treemap بقيم 0.004 و0.996 كان بيكتب على الخلية الأولى «0%»
    وهي شايلة جزء من المال؛ القارئ بيشوف صفر مكان مبلغ.
    """
    assert marks_extra._share_text(0.004) == "<1%"
    assert marks_extra._share_text(0.0001) == "<1%"
    assert marks_extra._share_text(0.0125) == "1%"
    assert marks_extra._share_text(0.5) == "50%"
    assert marks_extra._share_text(0.0) == "0%"


def test_a_share_follows_the_one_numeral_switch() -> None:
    """النسبة في خلية treemap بتتبع `NUMERALS`، مش اتجاه الرسم."""
    previous = numerals()
    try:
        assert marks_extra._share_text(0.33) == "33%"
        assert marks_extra._share_text(0.004) == "<1%"
        set_numerals("arabic")
        assert marks_extra._share_text(0.33) == "٣٣٪"
        assert marks_extra._share_text(0.004) == "<١٪"
    finally:
        set_numerals(previous)
