"""The renderer: golden images, engine-equal values, RTL, and refusal rules."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from matplotlib.figure import Figure
from PIL import Image
from tests.factories import chart_spec

from omni.format.numbers import numerals, set_numerals
from omni.viz import engine_bridge, render
from omni.viz.aggregate import identifier
from omni.viz.lint import ChartLintError
from omni.viz.models import (
    Axis,
    Channel,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
    Scale,
    ScaleType,
)
from omni.viz.render import RenderError
from omni.viz.shaping import format_number, shape

GOLDEN = Path("tests/golden/viz")
MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو"]
VALUES = [120.0, 200.0, 150.0, 320.0, 90.0]


def rows() -> list[dict[str, object]]:
    """Five months of one measure."""
    return [{"month": month, "total": value} for month, value in zip(MONTHS, VALUES, strict=True)]


def test_render_is_byte_identical_twice(tmp_path: Path) -> None:
    first = render.render(chart_spec(), rows(), tmp_path / "a.png")
    second = render.render(chart_spec(), rows(), tmp_path / "b.png")
    assert first.path.read_bytes() == second.path.read_bytes()


def test_golden_image_matches_within_tolerance(tmp_path: Path) -> None:
    """الرسمة الذهبية بتحمل رقم كل عمود: المحاسب مش هيقيس بعينه على ورق."""
    GOLDEN.mkdir(parents=True, exist_ok=True)
    golden = GOLDEN / "column-rtl.png"
    produced = render.render(chart_spec(show_values=True), rows(), tmp_path / "column.png")
    assert len(produced.value_labels) == len(VALUES)
    assert all(label for label in produced.value_labels), produced.value_labels
    if not golden.exists():
        golden.write_bytes(produced.path.read_bytes())
    difference = np.asarray(Image.open(produced.path).convert("RGB"), dtype=float) - np.asarray(
        Image.open(golden).convert("RGB"), dtype=float
    )
    mean_absolute = float(np.abs(difference).mean())
    assert mean_absolute <= 2.0, f"golden image drifted by {mean_absolute:.2f}/255 per channel"


def test_plotted_values_equal_the_engine_values(tmp_path: Path) -> None:
    measured = [engine_bridge.measured_number(Decimal(str(value))) for value in VALUES]
    report_rows = [
        {"month": month, "total": float(measured_value)}
        for month, measured_value in zip(MONTHS, measured, strict=True)
    ]
    result = render.render(chart_spec(), report_rows, tmp_path / "values.png")
    assert [str(value) for value in result.values] == [str(value) for value in measured]


def test_rtl_puts_the_first_category_on_the_right(tmp_path: Path) -> None:
    result = render.render(chart_spec(), rows(), tmp_path / "rtl.png")
    assert result.direction == "rtl"
    assert result.x_inverted is True


def test_ltr_theme_does_not_invert_the_axis(tmp_path: Path) -> None:
    spec = chart_spec(theme={"direction": "ltr"})
    result = render.render(spec, rows(), tmp_path / "ltr.png")
    assert result.direction == "ltr"
    assert result.x_inverted is False


def bar_spec(**overrides: object):
    """A horizontal bar: categories ride the vertical axis, amounts the horizontal."""
    return chart_spec(
        mark=MarkType.BAR,
        encoding={
            Channel.X: FieldRef(field="month", dtype="text"),
            Channel.Y: FieldRef(field="total", dtype="money"),
        },
        **overrides,
    )


def test_rtl_bar_starts_its_baseline_beside_the_labels(tmp_path: Path) -> None:
    """A reversed value axis keeps a bar growing out of the label it belongs to."""
    result = render.render(bar_spec(), rows(), tmp_path / "bar.png")
    assert result.direction == "rtl"
    assert result.x_inverted is True
    assert result.value_axis_side == "right"


def test_axis_titles_sit_on_the_axis_they_describe(tmp_path: Path) -> None:
    """On a bar the value axis is the horizontal one, so its title goes there."""
    result = render.render(bar_spec(), rows(), tmp_path / "bar-titles.png")
    titles = dict(result.axis_titles)
    assert titles["x"] == "الإجمالي"
    assert titles["y"] == "الشهر"


def test_rtl_column_keeps_its_value_axis_on_the_tick_side(tmp_path: Path) -> None:
    """The vertical value axis and its spine stand on the right in RTL."""
    result = render.render(chart_spec(), rows(), tmp_path / "column-side.png")
    assert result.value_axis_side == "right"
    titles = dict(result.axis_titles)
    assert titles["x"] == "الشهر"
    assert titles["y"] == "الإجمالي"


def test_ltr_column_keeps_its_value_axis_on_the_left(tmp_path: Path) -> None:
    spec = chart_spec(theme={"direction": "ltr"})
    result = render.render(spec, rows(), tmp_path / "column-ltr-side.png")
    assert result.value_axis_side == "left"
    titles = dict(result.axis_titles)
    assert titles["x"] == "Month"
    assert titles["y"] == "Total"


def test_truncated_baseline_is_refused(tmp_path: Path) -> None:
    spec = chart_spec(
        scales=[Scale(channel=Channel.Y, type=ScaleType.LINEAR, domain=[100.0, 400.0])]
    )
    with pytest.raises(ChartLintError, match="LINT001"):
        render.render(spec, rows(), tmp_path / "bad.png")


def test_small_multiples_refuses_a_missing_x_channel_by_name(tmp_path: Path) -> None:
    spec = chart_spec(
        mark=MarkType.SMALL_MULTIPLES,
        encoding={
            Channel.ROW: FieldRef(field="month", dtype="text"),
            Channel.COLUMN: FieldRef(field="total", dtype="money"),
        },
        axes=[],
    )
    with pytest.raises(RenderError, match=r"small_multiples.*channel 'x'"):
        render.render(spec, rows(), tmp_path / "panels.png")


def test_integrity_line_carries_the_aggregation(tmp_path: Path) -> None:
    spec = chart_spec(
        encoding={
            Channel.X: FieldRef(field="month", dtype="text"),
            Channel.Y: FieldRef(field="total", dtype="money", aggregate="sum"),
        },
        integrity=Integrity(
            aggregated=True,
            aggregation_labels=["sum(total)"],
            plotted_row_count=5,
            source_row_count=5,
        ),
    )
    result = render.render(spec, rows(), tmp_path / "agg.png")
    assert "sum(total)" in result.integrity_text


def test_presentation_forms_are_refused() -> None:
    with pytest.raises(ValueError, match="presentation forms"):
        shape("ﺮﻬﺸﻟﺍ")


def test_numbers_keep_a_plain_minus_and_grouped_thousands() -> None:
    """الفاصلة آلاف، والسالب بعلامة ناقص عادية، والأرقام من المفتاح الواحد."""
    previous = numerals()
    try:
        assert format_number(Decimal("-1234.5"), places=2) == "-1,234.50"
        set_numerals("arabic")
        assert format_number(Decimal("-1234.5"), places=2) == "-١,٢٣٤.٥٠"
        set_numerals("latin")
    finally:
        set_numerals(previous)


@pytest.mark.parametrize(
    ("mark", "encoding", "extra"),
    [
        (
            MarkType.BAR,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.LINE,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.AREA,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.POINT,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (MarkType.TICK, {Channel.X: FieldRef(field="total", dtype="money")}, {}),
        (MarkType.HISTOGRAM, {Channel.X: FieldRef(field="total", dtype="money")}, {}),
        (
            MarkType.WATERFALL,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.PARETO,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.BOX,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.VIOLIN,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.FUNNEL,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.GAUGE,
            {Channel.Y: FieldRef(field="total", dtype="money")},
            {"scales": [Scale(channel=Channel.Y, type=ScaleType.LINEAR, domain=[0.0, 400.0])]},
        ),
        (
            MarkType.CONTROL_CHART,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
        (
            MarkType.HEATMAP,
            {
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="region", dtype="text"),
                Channel.COLOR: FieldRef(field="total", dtype="money"),
            },
            {},
        ),
    ],
)
def test_supported_marks_draw(tmp_path: Path, mark: MarkType, encoding: dict, extra: dict) -> None:
    columns = sorted({ref.field for ref in encoding.values()} | {"region"})
    heatmap_rows = [
        {"month": MONTHS[index % 5], "region": ["القاهرة", "الجيزة"][index % 2], "total": value}
        for index, value in enumerate(VALUES)
    ]
    spec = chart_spec(
        mark=mark,
        encoding=encoding,
        data=DataRef(
            dataset_id="dataset:sales",
            dataset_hash=chart_spec().data.dataset_hash,
            row_count=5,
            columns=columns,
        ),
        axes=[
            Axis(channel=channel, title_ar=title_ar, title_en=title_en)
            for channel, title_ar, title_en in (
                (Channel.X, "الشهر", "Month"),
                (Channel.Y, "الإجمالي", "Total"),
            )
            if channel in encoding
        ],
        **extra,
    )
    result = render.render(spec, heatmap_rows, tmp_path / f"{mark.value}.png")
    assert result.marks_drawn > 0
    assert result.path.stat().st_size > 1000


def test_identifier_accepts_arabic_and_quotes_what_it_used_to_refuse() -> None:
    """Arabic is a name, and an odd name is quoted rather than refused.

    القاعدة اتغيّرت ٩ ديسمبر: الاقتباس بدل الرفض. ملف مش بيفتح أسوأ من خلية
    غريبة، فالاسم اللي فيه مسافة أو «;» بيتحوّل لمرجع عمود واحد بدل ما يوقف
    القراءة. اللي بيفضل مرفوض هو اللي مش اسم أصلًا: النص الفاضي.
    """
    assert identifier("المنطقة") == "المنطقة"
    assert identifier("_x1") == "_x1"
    assert identifier("اسم مع مسافة") == '"اسم مع مسافة"'
    assert identifier('"q"') == '"""q"""'
    assert identifier("bad;name") == '"bad;name"'
    assert identifier("1abc") == '"1abc"'
    assert identifier("a-b") == '"a-b"'
    with pytest.raises(ValueError, match="is not a column name"):
        identifier("")


def test_forty_categories_fold_into_the_cap_and_say_so(tmp_path: Path) -> None:
    """Past the cap the rest are folded, announced, and their total kept.

    Every bar used to stay and only the labels thinned. The user's decision on
    2026-12-08 replaced that: a chart draws at most thirty categories plus one
    row for the rest, and the reader is told how many were folded.
    """
    many = [{"month": f"فئة {index + 1}", "total": float(100 + index)} for index in range(40)]
    result = render.render(chart_spec(), many, tmp_path / "forty.png")
    assert result.marks_drawn == 31
    assert len(result.values) == 31
    assert result.aggregation.applied is True
    assert result.aggregation.hidden == 10
    assert sum(result.values) == pytest.approx(sum(float(100 + index) for index in range(40)))
    labels = render._thin_labels([f"فئة {index + 1}" for index in range(40)])
    assert sum(1 for label in labels if label) <= render.MAX_TICK_LABELS
    assert labels[0] != ""
    assert render._thin_labels(["أ", "ب"]) == ["أ", "ب"]


def test_a_line_and_a_point_carry_a_box_per_value(tmp_path: Path) -> None:
    """The inspector must find a box for any value, not only for bars."""
    five = [{"month": f"فئة {index + 1}", "total": float(100 + index * 10)} for index in range(5)]
    for mark in (MarkType.LINE, MarkType.POINT, MarkType.AREA):
        spec = chart_spec().model_copy(update={"mark": mark})
        result = render.render(spec, five, tmp_path / f"{mark.value}.png")
        assert len(result.boxes) == 5, mark
        label, box = result.boxes[0]
        assert label == "فئة 1"
        assert box[0] < box[2]
        assert box[1] < box[3]


def test_the_chart_caption_names_its_source_in_arabic(tmp_path: Path, monkeypatch) -> None:
    """The caption sits inside an Arabic interface, so it says so in Arabic.

    It used to read ``provenance: <node>``: an English word in the corner of every
    chart in a right-to-left product.
    """
    written: list[str] = []
    original = Figure.text

    def spy(self: Figure, x: float, y: float, text: str, *args: object, **kwargs: object) -> object:
        written.append(str(text))
        return original(self, x, y, text, *args, **kwargs)

    monkeypatch.setattr(Figure, "text", spy)
    # مجموعة بيانات ليها اسم بيعرضه البرنامج: الاسم هو اللي بيتكتب، مش المعرّف.
    named = chart_spec(
        data=DataRef(
            dataset_id="dataset:sales",
            dataset_hash="0" * 63 + "1",
            row_count=12,
            columns=["month", "total"],
            label_ar="ملاحظات المراجعة",
        )
    )
    render.render(named, rows(), tmp_path / "caption.png")
    assert written
    assert not any("provenance" in text for text in written)
    assert any("مصدر البيانات: ملاحظات المراجعة" in text for text in written)

    # ومن غير اسم، المعرّف الداخلي ما بيتكتبش خالص.
    written.clear()
    render.render(chart_spec(), rows(), tmp_path / "no-name.png")
    assert not any("مصدر البيانات" in text for text in written)


class TestAxisLabelsKeepTicksApart:
    """محور الأرقام لازم يفرّق بين العلامات، مش يقرّبها لصفر.

    العيب المقاس: العلامات كانت بتتنسّق دائمًا بصفر منازل، فمحور عليه
    0.25 و0.5 و0.75 كان بيتكتب «0, 0, 1» — أربع قيم مختلفة وثلاث علامات
    بتقول صفر. ومحور أسهم 0.02 و0.04 و0.06 كان كله «0».
    """

    def test_small_ticks_get_enough_decimals_to_stay_distinct(self) -> None:
        """0.25/0.5/0.75 تظهر 0.25/0.50/0.75، و0.02/0.04/0.06 كذلك."""
        # الشكل ونظام الأرقام من `omni.format.numbers` (المفتاح الواحد = لاتيني).
        assert render._tick_text([0.25, 0.5, 0.75, 1.0], numeric=True) == [
            "0.25",
            "0.50",
            "0.75",
            "1.00",
        ]
        assert render._tick_text([0.0, 0.02, 0.04, 0.06], numeric=True) == [
            "0.00",
            "0.02",
            "0.04",
            "0.06",
        ]

    def test_a_thousands_axis_keeps_its_whole_numbers(self) -> None:
        """محور بالآلاف يفضل «250, 500, 750» من غير منازل زيادة."""
        assert render._tick_text([250, 500, 750, 1000], numeric=True) == [
            "250",
            "500",
            "750",
            "1,000",
        ]

    def test_money_ticks_keep_their_cents(self) -> None:
        """ومحور فلوس بيحتفظ بالقروش."""
        assert render._tick_text([1234.56, 2469.12], numeric=True) == ["1,234.56", "2,469.12"]

    def test_a_negative_tick_keeps_its_sign(self) -> None:
        """والسالب ما يبقاش «-0»."""
        assert render._tick_text([-0.5, 0.0, 0.5], numeric=True) == ["-0.5", "0.0", "0.5"]
