"""صيغة المحور بتتنفّذ، وسطر المصدر بيتشال لما الكارت بيسمّي مصدره.

العيب اللي الاختبارات دي بتحرسه: `label_format` كان موجود في السكيما ومحدش
بيقراه، فأرقام المحور كانت بتطلع ٣٠٠٠ بدل ٣٬٠٠٠٫٠٠ على شاشة محاسب.
"""

from __future__ import annotations

import pytest

from omni.viz.design_style import ChartStyle
from omni.viz.render import RenderError, _caption_parts, _label_formatter


@pytest.mark.parametrize(
    ("pattern", "value", "expected"),
    [
        ("#,##0.00", 3000, "3,000.00"),
        ("#,##0", 3000, "3,000"),
        ("0", 3000, "3000"),
        ("0.00", 12.5, "12.50"),
        ("0%", 0.42, "42%"),
        ("#,##0.0", 1234.56, "1,234.6"),
    ],
)
def test_a_declared_format_reaches_the_tick_label(
    pattern: str, value: float, expected: str
) -> None:
    assert _label_formatter(pattern)(value) == expected


@pytest.mark.parametrize("pattern", ["currency", "#,##0.0#", "0.0.0", ""])
def test_a_format_the_renderer_cannot_honour_is_refused(pattern: str) -> None:
    with pytest.raises(RenderError):
        _label_formatter(pattern)


def _spec(**updates: object) -> object:
    from omni.viz.models import ChartSpec  # noqa: PLC0415

    payload: dict[str, object] = {
        "chart_id": "label-format",
        "title_ar": "المبلغ حسب البند",
        "title_en": "amount by item",
        "mark": "column",
        "data": {
            "dataset_id": "t",
            "dataset_hash": "a" * 64,
            "row_count": 2,
            "columns": ["label", "value"],
        },
        "encoding": {
            "x": {"field": "label", "dtype": "text"},
            "y": {"field": "value", "dtype": "money"},
        },
        "axes": [
            {"channel": "x", "title_ar": "البند", "title_en": "item"},
            {
                "channel": "y",
                "title_ar": "المبلغ",
                "title_en": "amount",
                "label_format": "#,##0.00",
            },
        ],
        "created_at": "2026-12-11T00:00:00+00:00",
        "provenance_node_id": "b" * 64,
    }
    payload.update(updates)
    return ChartSpec.model_validate(payload)


def test_the_declared_format_lands_on_the_axis_the_spec_names() -> None:
    """الصيغة بتتحط على محور القيمة نفسه، والعلامات اللي بتترسم بتحملها."""
    import matplotlib  # noqa: PLC0415
    import matplotlib.pyplot as plt  # noqa: PLC0415

    matplotlib.use("Agg")

    from omni.viz.render import _apply_label_formats  # noqa: PLC0415

    figure, axes = plt.subplots()
    try:
        axes.set_yticks([0, 1000, 2000, 3000])
        _apply_label_formats(axes, _spec())
        figure.canvas.draw()
        assert [label.get_text() for label in axes.get_yticklabels()] == [
            "0.00",
            "1,000.00",
            "2,000.00",
            "3,000.00",
        ]
    finally:
        plt.close(figure)


def test_a_chart_with_a_declared_format_renders_to_a_file(tmp_path: object) -> None:
    from pathlib import Path  # noqa: PLC0415

    from omni.viz.render import render  # noqa: PLC0415

    target = Path(str(tmp_path)) / "chart.png"
    series = [{"label": "إيجار", "value": 1200.0}, {"label": "رواتب", "value": 3400.0}]
    render(_spec(), series, target)
    assert target.exists()
    assert target.stat().st_size > 0


#: البيانات اللي `_spec` بيبنيها، عشان تست يزوّد اسم مصدر من غير ما يكتب قاموس تاني.
_DATA = {
    "dataset_id": "t",
    "dataset_hash": "a" * 64,
    "row_count": 2,
    "columns": ["label", "value"],
}


def test_a_chart_without_a_source_name_carries_no_source_line() -> None:
    """مفيش اسم مصدر → مفيش سطر مصدر، مفيش سطر خالص."""
    spec = _spec()
    kept = _caption_parts(spec, ChartStyle(show_caption=True), [], "")
    dropped = _caption_parts(spec, ChartStyle(show_caption=True, show_source=False), [], "")
    assert kept == []
    assert dropped == []


def test_an_internal_node_id_never_stands_in_for_a_source_name() -> None:
    """المعرّف الداخلي (`b`×64) موجود في السكيما، ومش بيتطبع كأنه مصدر."""
    spec = _spec()
    assert spec.provenance_node_id == "b" * 64
    assert _caption_parts(spec, ChartStyle(show_caption=True), [], "") == []


def test_a_named_source_reaches_the_caption_line() -> None:
    """لما المجموعة ليها اسم بيعرضه البرنامج، السطر بيظهر بالاسم ده."""
    spec = _spec(data={**_DATA, "label_ar": "مبيعات ٢٠٢٦", "label_en": "sales 2026"})
    parts = _caption_parts(spec, ChartStyle(show_caption=True), [], "")
    assert parts == ["مصدر البيانات: مبيعات ٢٠٢٦"]


def test_the_integrity_note_survives_even_when_the_source_line_is_dropped() -> None:
    spec = _spec()
    parts = _caption_parts(
        spec, ChartStyle(show_caption=True, show_source=False), ["top 5 + أخرى"], "جُمّعت البيانات"
    )
    assert parts == ["top 5 + أخرى", "جُمّعت البيانات"]
