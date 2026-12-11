"""Golden images for the eight marks the first renderer left out.

A chart can keep every number right and still be wrong: a label lands on a bar, a
cell loses its name, a layout collapses to a ring. These tests hold each mark to a
stored picture and fail when the pixels move. The comparison is tolerant enough
for a different anti-aliasing build and strict enough to catch a layout change,
which the last test in this file proves.

Regenerate after an intended visual change::

    OMNI_REGEN_GOLDEN=1 pytest tests/test_viz_golden_images.py
"""

from __future__ import annotations

import os
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image
from tests.factories import FAKE_SHA, chart_spec

from omni.viz import render
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType

matplotlib.use("Agg")

#: Where the reference pictures live, and how far a render may drift from them.
GOLDEN_DIR = Path(__file__).parent / "golden" / "viz"
GOLDEN_TOLERANCE = 2.0
GOLDEN_SIZE = (4.0, 2.24)


def _field(name: str, dtype: str) -> FieldRef:
    return FieldRef(field=name, dtype=dtype)


def _spec(
    mark: MarkType,
    encoding: dict[Channel, FieldRef],
    columns: list[str],
    rows: list[dict[str, object]],
    title: str,
) -> ChartSpec:
    return chart_spec(
        mark=mark,
        encoding=encoding,
        axes=[],
        title_ar=title,
        title_en=title,
        data=DataRef(
            dataset_id="dataset:golden",
            dataset_hash=FAKE_SHA,
            row_count=len(rows),
            columns=columns,
        ),
    )


def _treemap() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"cat": name, "val": value}
        for name, value in [
            ("إيجار", 420.0),
            ("رواتب", 380.0),
            ("تسويق", 150.0),
            ("صيانة", 90.0),
            ("نقل", 60.0),
            ("أخرى", 40.0),
        ]
    ]
    spec = _spec(
        MarkType.TREEMAP,
        {Channel.COLOR: _field("cat", "text"), Channel.SIZE: _field("val", "money")},
        ["cat", "val"],
        rows,
        "المصروف حسب البند",
    )
    return spec, rows


def _sunburst() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"path": "→".join(parts), "val": value}
        for *parts, value in [
            ("الإيرادات", "المبيعات", 520.0),
            ("الإيرادات", "الخدمات", 180.0),
            ("المصروفات", "الرواتب", 380.0),
            ("المصروفات", "الإيجار", 420.0),
        ]
    ]
    spec = _spec(
        MarkType.SUNBURST,
        {Channel.COLOR: _field("path", "text"), Channel.SIZE: _field("val", "money")},
        ["path", "val"],
        rows,
        "توزيع البنود على أبواب الميزانية",
    )
    return spec, rows


def _sankey() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"edge": edge, "val": value}
        for edge, value in [
            ("الخزينة→الرواتب", 380.0),
            ("الخزينة→الإيجار", 420.0),
            ("الخزينة→التسويق", 150.0),
            ("الرواتب→موظفون", 380.0),
            ("الإيجار→ملاك", 420.0),
            ("التسويق→قنوات", 150.0),
        ]
    ]
    spec = _spec(
        MarkType.SANKEY,
        {Channel.DETAIL: _field("edge", "text"), Channel.Y: _field("val", "money")},
        ["edge", "val"],
        rows,
        "مسار التدفقات النقدية",
    )
    return spec, rows


def _network() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"edge": edge, "val": value}
        for edge, value in [
            ("الشركة الأم→فرع القاهرة", 9.0),
            ("الشركة الأم→فرع الجيزة", 7.0),
            ("الشركة الأم→فرع الإسكندرية", 5.0),
            ("فرع القاهرة→فرع الجيزة", 4.0),
            ("فرع الجيزة→فرع الإسكندرية", 3.0),
            ("فرع القاهرة→مورد أ", 2.0),
            ("فرع الإسكندرية→مورد ب", 1.5),
        ]
    ]
    spec = _spec(
        MarkType.NETWORK,
        {Channel.DETAIL: _field("edge", "text"), Channel.Y: _field("val", "money")},
        ["edge", "val"],
        rows,
        "الحركة بين الحسابات",
    )
    return spec, rows


def _map() -> tuple[ChartSpec, list[dict[str, object]]]:
    places = [
        ("القاهرة", 30.12, 31.24, 30.0),
        ("الجيزة", 30.01, 31.21, 22.0),
        ("الإسكندرية", 31.20, 29.92, 15.0),
        ("أسوان", 24.09, 32.90, 6.0),
        ("بورسعيد", 31.26, 32.30, 9.0),
        ("المنصورة", 31.04, 31.38, 12.0),
    ]
    rows = [
        {"geo": f"{latitude},{longitude}", "val": value, "name": name}
        for name, latitude, longitude, value in places
    ]
    spec = _spec(
        MarkType.MAP,
        {Channel.GEO: _field("geo", "text"), Channel.SIZE: _field("val", "money")},
        ["geo", "val", "name"],
        rows,
        "الفروع على الخريطة",
    )
    return spec, rows


def _radar() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"kpi": name, "val": value}
        for name, value in [
            ("السيولة", 8.0),
            ("الربحية", 6.0),
            ("النمو", 7.0),
            ("الديون", 4.0),
            ("الكفاءة", 9.0),
        ]
    ]
    spec = _spec(
        MarkType.RADAR,
        {Channel.X: _field("kpi", "text"), Channel.Y: _field("val", "number")},
        ["kpi", "val"],
        rows,
        "مؤشرات الأداء الرئيسية",
    )
    return spec, rows


def _calendar() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [{"day": f"2026-10-{day:02d}", "val": float((day * 7) % 23)} for day in range(1, 32)] + [
        {"day": f"2026-11-{day:02d}", "val": float((day * 11) % 29)} for day in range(1, 29)
    ]
    spec = _spec(
        MarkType.CALENDAR_HEATMAP,
        {Channel.X: _field("day", "date"), Channel.COLOR: _field("val", "money")},
        ["day", "val"],
        rows,
        "الحركة اليومية — أكتوبر ونوفمبر 2026",
    )
    return spec, rows


def _bullet() -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [
        {"item": name, "val": value}
        for name, value in [
            ("الرواتب", 380.0),
            ("الإيجار", 420.0),
            ("التسويق", 150.0),
            ("الصيانة", 90.0),
        ]
    ]
    spec = _spec(
        MarkType.BULLET,
        {Channel.Y: _field("val", "money"), Channel.X: _field("item", "text")},
        ["item", "val"],
        rows,
        "المصروف الفعلي مقابل المستهدف",
    )
    return spec, rows


#: One builder per mark, keyed by the name of its golden image.
BUILDERS = {
    "treemap": _treemap,
    "sunburst": _sunburst,
    "sankey": _sankey,
    "network": _network,
    "map": _map,
    "radar": _radar,
    "calendar_heatmap": _calendar,
    "bullet": _bullet,
}


def _render(mark: str, target: Path, *, variant: bool = False) -> Path:
    spec, rows = BUILDERS[mark]()
    if variant:
        # Same mark, different numbers: the picture has to move.
        rows = [{**row, "val": float(index + 1) * 3.0} for index, row in enumerate(rows)]
    return render.render(spec, rows, target, strict=False, size=GOLDEN_SIZE).path


def _difference(one: Path, other: Path) -> float:
    """Mean absolute pixel difference on the 0-255 scale."""
    first = np.asarray(Image.open(one).convert("RGB"), dtype=float)
    second = np.asarray(Image.open(other).convert("RGB"), dtype=float)
    if first.shape != second.shape:
        return float("inf")
    return float(np.abs(first - second).mean())


@pytest.mark.parametrize("mark", sorted(BUILDERS))
def test_a_mark_matches_its_golden_image(mark: str, tmp_path: Path) -> None:
    golden = GOLDEN_DIR / f"{mark}.png"
    drawn = _render(mark, tmp_path / f"{mark}.png")
    if os.environ.get("OMNI_REGEN_GOLDEN"):
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_bytes(drawn.read_bytes())
    if not golden.exists():
        pytest.skip(f"no golden image for {mark}; run with OMNI_REGEN_GOLDEN=1 to store one")

    assert _difference(golden, drawn) <= GOLDEN_TOLERANCE


def test_the_golden_comparison_rejects_a_chart_with_different_numbers(tmp_path: Path) -> None:
    """A check that cannot fail proves nothing: different data must move the pixels."""
    golden = GOLDEN_DIR / "treemap.png"
    if not golden.exists():
        pytest.skip("no golden image stored yet")
    changed = _render("treemap", tmp_path / "changed.png", variant=True)

    assert _difference(golden, changed) > GOLDEN_TOLERANCE
