"""أرقام على الأعمدة، وجملة الرسم المسطح.

التقارير بتتطبع، والورق مافيهوش hover: رقم على كل عمود هو الفرق بين تقرير
يتقرأ وتقرير لازم حد يفتح الشاشة جنبه. وعلى الناحية التانية، رسم كله أصفار
من غير جملة بيبان كأنه رسم واقع، فبيقول «لا فروق» بنفسه.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image
from tests.factories import chart_spec

from omni.format.numbers import numerals, set_numerals
from omni.reporting import figures
from omni.viz import render as render_module
from omni.viz.models import Axis, Channel, MarkType
from omni.viz.render import (
    LABEL_CLEARANCE,
    VALUE_LABEL_POINTS,
    _label_stride,
    _value_label_text,
    render,
)
from omni.viz.templates import DatasetContract, build, required_columns

matplotlib.use("Agg")

MONTHS = ["يناير", "فبراير", "مارس", "أبريل"]
VALUES = [120.0, 160.0, 200.0, 240.0]


def _rows(values: list[float]) -> list[dict[str, object]]:
    return [{"month": month, "total": value} for month, value in zip(MONTHS, values, strict=True)]


def _first_bar_top(array: np.ndarray, run: int = 40) -> int:
    """أول صف فيه امتداد غامق متصل بعرض عمود: يعني قمة أعلى عمود."""
    for row in range(array.shape[0]):
        best = current = 0
        for dark in array[row] < 120:
            current = current + 1 if dark else 0
            best = max(best, current)
        if best >= run:
            return row
    raise AssertionError("no bar found in the picture")


def _ink_above_the_tallest_bar(path: Path) -> int:
    """الحبر فوق قمة أعلى عمود، جوه مساحة الرسم بس (من غير تسميات المحور).

    ده المكان الوحيد اللي مينفعش يبان فيه حاجة غير رقم العمود: لو الأرقام
    مقفولة، المنطقة دي فاضية تمامًا.
    """
    array = np.asarray(Image.open(path).convert("L"))
    top = _first_bar_top(array)
    width = array.shape[1]
    band = array[max(top - 14, 0) : top - 2, int(width * 0.10) : int(width * 0.80)] < 120
    return int(band.sum())


def test_show_values_writes_one_label_per_column_and_the_default_writes_none(
    tmp_path: Path,
) -> None:
    rows = _rows(VALUES)
    off = render(chart_spec(), rows, tmp_path / "off.png", fmt="png", dpi=100)
    on = render(chart_spec(show_values=True), rows, tmp_path / "on.png", fmt="png", dpi=100)
    assert off.value_labels == ()
    assert on.value_labels == ("120", "160", "200", "240")
    # الرقم لازم يبان على الصورة نفسها، مش في النتيجة بس: فوق قمة أعلى عمود
    # المنطقة فاضية لما الأرقام مقفولة، وفيها حبر لما تتكتب.
    assert _ink_above_the_tallest_bar(tmp_path / "off.png") == 0
    assert _ink_above_the_tallest_bar(tmp_path / "on.png") > 0


def test_show_values_puts_the_label_below_a_bar_that_hangs_below_zero(
    tmp_path: Path,
) -> None:
    rows = _rows([-120.0, -160.0, -200.0, -240.0])
    result = render(chart_spec(show_values=True), rows, tmp_path / "neg.png", fmt="png", dpi=100)
    assert result.value_labels == ("-120", "-160", "-200", "-240")
    array = np.asarray(Image.open(tmp_path / "neg.png").convert("L"))
    assert int((array < 120).sum()) > 0


def test_bar_charts_carry_their_value_labels_too(tmp_path: Path) -> None:
    result = render(
        chart_spec(show_values=True, mark=MarkType.BAR),
        _rows(VALUES),
        tmp_path / "bar.png",
        fmt="png",
        dpi=100,
    )
    assert result.value_labels == ("120", "160", "200", "240")


def test_a_chart_whose_values_are_all_zero_says_no_differences(tmp_path: Path) -> None:
    path = tmp_path / "flat.png"
    result = render(
        chart_spec(show_values=True),
        _rows([0.0, 0.0, 0.0, 0.0]),
        path,
        fmt="png",
        dpi=100,
    )
    assert result.flat_note == "لا فروق"
    # الجملة بتغني عن صفر على كل عمود، والصفوف دي كانت بتلزق في عنوان المحور.
    assert result.value_labels == ()
    # والجملة بتقع على خط الصفر، فلازم خلفيتها تقطع الخط: أطول امتداد أبيض
    # في نص الصف اللي فيه الخط أطول من أي فراغ بين حرفين.
    array = np.asarray(Image.open(path).convert("L"))
    row_index = int(np.argmax((array < 200).sum(axis=1)))
    middle = array[row_index, array.shape[1] // 3 : 2 * array.shape[1] // 3]
    runs = np.diff(np.flatnonzero(np.concatenate(([1], np.diff(middle == 255), [1]))))
    assert runs.size
    assert int(runs.max()) > 40


def test_a_chart_with_values_says_nothing_about_being_flat(tmp_path: Path) -> None:
    result = render(chart_spec(), _rows(VALUES), tmp_path / "v.png", fmt="png", dpi=100)
    assert result.flat_note == ""


def test_the_report_bridge_turns_value_labels_on_and_says_so_in_the_spec(
    tmp_path: Path,
) -> None:
    figure = figures.figure_for(
        chart_spec(), _rows(VALUES), tmp_path / "charts", dpi=100, size=(6.0, 3.0)
    )
    written = Path(figure.spec_path).read_text(encoding="utf-8")
    assert '"show_values": true' in written
    assert Path(figure.image_path or "").exists()


def test_the_report_bridge_leaves_value_labels_off_when_asked(
    tmp_path: Path,
) -> None:
    figure = figures.figure_for(
        chart_spec(),
        _rows(VALUES),
        tmp_path / "charts",
        dpi=100,
        size=(6.0, 3.0),
        show_values=False,
    )
    written = Path(figure.spec_path).read_text(encoding="utf-8")
    assert '"show_values": true' not in written


def test_the_axis_title_comes_from_the_spec_not_from_the_renderer(
    tmp_path: Path,
) -> None:
    """عنوان المحور بيتقري من السبيك، فمفيش رسمة بتورّث عنوان رسمة تانية."""
    cash = render(
        chart_spec(
            chart_id="net-cash",
            title_ar="صافي التدفق النقدي",
            title_en="Net cash flow",
            axes=[
                Axis(channel=Channel.X, title_ar="الشهر", title_en="Month"),
                Axis(channel=Channel.Y, title_ar="الصافي: مليون جنيه", title_en="Net"),
            ],
        ),
        _rows(VALUES),
        tmp_path / "cash.png",
        fmt="png",
        dpi=100,
    )
    revenue = render(chart_spec(), _rows(VALUES), tmp_path / "revenue.png", fmt="png", dpi=100)
    assert dict(cash.axis_titles)["y"] == "الصافي: مليون جنيه"
    assert dict(revenue.axis_titles)["y"] == "الإجمالي"
    assert cash.axis_titles != revenue.axis_titles


@pytest.mark.parametrize(
    ("value", "expected"),
    [(120.0, "120"), (120.5, "120.50"), (-3.25, "-3.25")],
)
def test_the_label_text_is_the_same_number_the_rest_of_the_product_writes(
    value: float, expected: str
) -> None:
    assert _value_label_text(value) == expected


def test_a_value_label_gets_its_own_room_so_it_never_touches_the_axis(
    tmp_path: Path,
) -> None:
    """الرقم تحت العمود السالب محتاج مساحة، والمحور بيسيب ٥٪ بس.

    على رسمة عريضة وقصيرة (نسبة ٢.٤:١) الرقم كان بيلزق في تسميات المحور،
    فالمحور بقى بيتمدّد عند الناحية اللي بيتكتب فيها رقم.
    """
    rows = _rows([-120.0, -160.0, -200.0, -240.0])
    plain = render(
        chart_spec(), rows, tmp_path / "plain.png", fmt="png", size=(6.69, 2.79), dpi=100
    )
    labelled = render(
        chart_spec(show_values=True),
        rows,
        tmp_path / "labelled.png",
        fmt="png",
        size=(6.69, 2.79),
        dpi=100,
    )
    low_plain, _ = plain.value_range
    low_labelled, _ = labelled.value_range
    assert low_labelled < low_plain
    # ١٢٪ من المدى على الأقل، مش بكسل واحد
    assert (low_plain - low_labelled) / abs(low_plain) > 0.1


def test_rp51_the_value_axis_keeps_its_ticks_when_the_chart_grows(tmp_path: Path) -> None:
    """عدد علامات محور القيم من المدى، مش من ارتفاع الرسمة.

    matplotlib بيختار العلامات من المساحة المتاحة، فنفس البيانات على رسمة عريضة
    قصيرة كانت بتطلع بعلامتين أو تلاتة، وعلى رسمة طويلة بتطلع بخمسة. الورق بيتطبع
    بمقاس واحد، فالمحور لازم يفضل زي ما هو.
    """
    rows = _rows([120.0, 160.0, 200.0, 240.0])
    short = render(
        chart_spec(show_values=True),
        rows,
        tmp_path / "short.png",
        fmt="png",
        size=(6.69, 2.79),
        dpi=100,
    )
    tall = render(
        chart_spec(show_values=True),
        rows,
        tmp_path / "tall.png",
        fmt="png",
        size=(6.69, 4.5),
        dpi=100,
    )
    assert len(short.value_ticks) >= 3, f"the axis has only {short.value_ticks}"
    assert short.value_ticks == tall.value_ticks, (
        f"short chart ticks {short.value_ticks}, tall chart ticks {tall.value_ticks}"
    )


def test_the_label_digits_follow_the_program_numeral_system() -> None:
    """المفتاح واحد (`omni.format.numbers.NUMERALS`)، فالاتجاه ما بيغيّرش الأرقام.

    قبل كده كان المحور والملصق بيتحوّلوا للأرقام العربية في الواجهة العربية بس،
    فالرسم الإنجليزي كان بيطلع بأرقام لاتينية في برنامج أرقامه عربية.
    """
    previous = numerals()
    try:
        assert _value_label_text(120.0) == "120"
        set_numerals("arabic")
        assert _value_label_text(120.0) == "١٢٠"
    finally:
        set_numerals(previous)


def test_the_catalogue_template_puts_the_number_on_every_bar() -> None:
    """القالب ده بيتطبع في التقارير، والورق مافيهوش مؤشر يقرا الرقم."""
    contract = DatasetContract(
        dataset_id="dataset:audit",
        dataset_hash="a" * 64,
        columns=required_columns("audit_overview"),
        row_count=3,
    )
    dashboard = build("audit_overview", contract)
    charts = [
        widget.spec for widget in dashboard.widgets if getattr(widget, "spec", None) is not None
    ]
    assert charts
    assert all(spec.show_values for spec in charts)


def test_narrow_bars_thin_the_labels_instead_of_stacking_them() -> None:
    """أعمدة كتير وضيقة: أقل أرقام على مسافات، مش رقم فوق رقم."""
    texts = [f"{1000 + index:,}" for index in range(40)]
    stride = _label_stride(texts, len(texts))

    assert stride > 1, stride
    # كل رقم مكتوب بعيد عن اللي جنبه بمقدار عرضه على الأقل.
    usable = render_module.CHART_WIDTH_INCHES * 72 - 90
    spacing = usable / len(texts) * stride
    widest = max(len(text) for text in texts) * VALUE_LABEL_POINTS * 0.62
    assert spacing >= widest * LABEL_CLEARANCE, (spacing, widest)


def test_a_few_bars_keep_every_label() -> None:
    """خمسة أعمدة واسعة: كل عمود بياخد رقمه."""
    texts = ["120", "200", "150", "320", "90"]
    assert _label_stride(texts, len(texts)) == 1
