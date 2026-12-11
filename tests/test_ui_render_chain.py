"""السلسلة من الرقم لحد النص اللي بيترسم في الخانة.

الـparsers بتاعت المصادر ليها اختباراتها؛ اللي هنا بيبدأ من القيمة اللي رجعت من
الـparser وبيقف عند النص اللي بيتبعت لـ`drawText`. الفرق مهم: القيمة ممكن تكون
صح واللي على الشاشة مش صح، واللي بيقرا الشاشة بيقرا رقم مش موجود في الملف.

بنلفّ الطريقتين اللي بينادوا `drawText` (`CellDelegate._draw_words` و
`_TotalRow._draw_word`) ونسجّل النص اللي استلموه، وبعدها بينادوا الأصل فبيرسموا
عادي. اللي بيتسجّل هو اللي اترسم، مش اللي إحنا فاكرين إنه هيترسم.
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

import pytest

pytest.importorskip("PySide6")
# من غير السطر ده الملف بيقع لما يتشغّل لوحده: مفيش شاشة في البيئة، وQt بيقفل.
# كان بيعدّي لأنه بيتشغّل ورا ملف تاني بيحط المتغير أول.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics, QImage
from PySide6.QtWidgets import QApplication

from omni.branding.money import number_text
from omni.ui.components import Column, DataTable, data_table
from omni.ui.components.data_table import fitted_words
from omni.ui.components.numbers import DASH, format_amount, format_number, format_percent

#: القيمة اللي رجعت من الـparser، والنص اللي لازم يوصل للشاشة.
AMOUNTS: tuple[tuple[float, str], ...] = (
    (51981.0, "51,981.00"),
    (-51981.0, "\u200e-51,981.00"),
    (0.0, "0.00"),
    (-0.0, "0.00"),
    (1234567.89, "1,234,567.89"),
    (0.01, "0.01"),
    (-0.01, "\u200e-0.01"),
    (999999999.99, "999,999,999.99"),
)

#: عمود المبلغ في شاشة مقارنة المصادر: أرقام، فلوس، والعرض من الشبكة.
MONEY_COLUMN = "amount"


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module, offscreen and right to left."""
    existing = QApplication.instance()
    application = existing if isinstance(existing, QApplication) else QApplication([])
    application.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    return application


def _rendered(
    column_width: int,
    values: list[Any],
    total: Any | None = None,
    signed: bool = False,
) -> list[str]:
    """Render a real grid and return the strings handed to `drawText`."""
    drawn: list[str] = []

    body = data_table.CellDelegate._draw_words
    pinned = data_table._TotalRow._draw_word

    def record_body(self: Any, painter: Any, rect: Any, align: int, words: str) -> None:
        drawn.append(words)
        body(self, painter, rect, align, words)

    def record_total(self: Any, painter: Any, box: Any, align: int, word: str) -> None:
        drawn.append(word)
        pinned(self, painter, box, align, word)

    data_table.CellDelegate._draw_words = record_body  # type: ignore[method-assign]
    data_table._TotalRow._draw_word = record_total  # type: ignore[method-assign]
    try:
        columns = [
            Column("code", "الكود", width=60),
            Column(
                MONEY_COLUMN,
                "المبلغ",
                kind="number",
                money=True,
                signed=signed,
                width=column_width,
            ),
        ]
        rows = [{"code": f"R{index}", "amount": value} for index, value in enumerate(values)]
        table = DataTable(columns, rows, "light")
        if total is not None:
            table.set_total({MONEY_COLUMN: total})
        table.resize(420, 360)
        table.show()
        QApplication.processEvents()
        image = QImage(420, 360, QImage.Format.Format_ARGB32)
        table.render(image)
        table.close()
    finally:
        data_table.CellDelegate._draw_words = body  # type: ignore[method-assign]
        data_table._TotalRow._draw_word = pinned  # type: ignore[method-assign]
    return drawn


def _money_texts(drawn: list[str]) -> list[str]:
    """The drawn strings that are not the row code column."""
    return [text for text in drawn if text and not text.startswith("R")]


@pytest.mark.parametrize(("value", "expected"), AMOUNTS)
def test_the_value_from_the_parser_is_the_text_on_the_screen(value: float, expected: str) -> None:
    """A number that fits its column reaches the screen exactly as it came."""
    drawn = _rendered(200, [value])
    assert expected in _money_texts(drawn)


def test_a_negative_zero_is_drawn_as_zero_not_as_minus_zero() -> None:
    """`-0.00` هو صفر: الشاشة بتقول `0.00` ومش بتحط إشارة على صفر."""
    drawn = _money_texts(_rendered(200, [-0.0]))
    assert "0.00" in drawn
    assert not any(text.lstrip("\u200e").startswith("-") for text in drawn)


def test_a_half_cent_is_rounded_up_to_the_cent_it_prints() -> None:
    """`0.005` بيتقري `0.01`: التقريب نص لفوق، ومش بيتقص لـ`0.00`."""
    assert "0.01" in _money_texts(_rendered(200, [0.005]))


def test_a_number_wider_than_its_column_says_it_is_cut() -> None:
    """رقم مش داخل الخانة بيتقص مع علامة، مش بيتقص في صمت كأنه رقم كامل.

    `1,234,567.89` في عمود 60px كان بيترسم `1,234,56` من غير أي علامة، والقارئ
    مكانش عنده طريقة يعرف إن الرقم ناقص. دلوقتي بينتهي بـ`…`.
    """
    drawn = _money_texts(_rendered(60, [1234567.89]))
    assert "1,234,567.89" not in drawn
    assert any(text.endswith("\u2026") for text in drawn), drawn


def test_the_total_row_says_it_is_cut_too() -> None:
    """سطر الإجمالي نفس الحكاية: الإجمالي اللي بيتقص لازم يقول إنه بيتقص."""
    drawn = _money_texts(_rendered(60, [0.01], total=1234567.89))
    assert "1,234,567.89" not in drawn
    assert any(text.endswith("\u2026") for text in drawn), drawn


def test_a_number_that_fits_is_drawn_whole() -> None:
    """الرقم اللي داخل الخانة مش بيتقص ومش بيتحط عليه علامة قص."""
    metrics = QFontMetrics(QFont())
    text = "51,981.00"
    assert fitted_words(metrics, text, metrics.horizontalAdvance(text) + 4) == text


def test_a_number_that_does_not_fit_is_elided_by_the_helper() -> None:
    """الدالة اللي القص بيمر منها: بتسيب اللي داخل وبتحط `…` على اللي مش داخل."""
    metrics = QFontMetrics(QFont())
    text = "1,234,567.89"
    assert fitted_words(metrics, text, 10).endswith("\u2026")
    assert fitted_words(metrics, text, 10) != text
    assert fitted_words(metrics, "", 10) == ""
    assert fitted_words(metrics, text, 0) == text


@pytest.mark.parametrize("value", [0.005, 0.015, -0.005, 51981.005, 2.675])
def test_a_float_and_a_decimal_of_the_same_amount_show_the_same_text(value: float) -> None:
    """نفس المبلغ بيطلع نفس النص، سواء الـparser رجّعه `float` ولا `Decimal`.

    كان `0.005` بfloat بيطلع `0.01` وبنفس القيمة `Decimal` بيطلع `0.00`: قرش
    مختلف على نفس الرقم، حسب نوع اللي رجّع من الـparser.
    """
    as_float = _money_texts(_rendered(200, [value]))
    as_decimal = _money_texts(_rendered(200, [Decimal(str(value))]))
    assert as_float == as_decimal


def test_a_small_negative_that_rounds_to_zero_shows_a_plain_zero() -> None:
    """`-0.004` بيتقرّب `0.00`، ومش بيترسم `-0.00` ولا بإشارة مخفية على صفر."""
    drawn = _money_texts(_rendered(200, [-0.004]))
    assert set(drawn) == {"0.00"}


def test_the_difference_column_does_not_put_a_sign_on_a_zero() -> None:
    """عمود الفرق بيقول الاتجاه، لكن الصفر مالوش اتجاه."""
    drawn = _money_texts(_rendered(200, [-0.004], signed=True))
    assert set(drawn) == {"0.00"}


def test_the_shared_rule_never_writes_a_minus_on_a_zero() -> None:
    """القاعدة المشتركة (`number_text`) كانت بتطلع `-0.00` في التقرير."""
    assert number_text(Decimal("-0.004"), column="مبلغ") == "0.00"


def test_a_long_decimal_amount_keeps_its_last_piastre() -> None:
    """مبلغ ١٦ خانة: الـDecimal بيتحوّل float فالقرش بيتغيّر، والخلية بتقرا الـDecimal.

    `Decimal("1234567890123456.78")` كان بيترسم `…456.75`، أي ٣ قروش ناقصة.
    """
    drawn = _money_texts(_rendered(320, [Decimal("1234567890123456.78")]))
    assert set(drawn) == {"1,234,567,890,123,456.78"}


#: شاشة مقارنة المصادر كاملة: عمود التحذير بياخد ٣٢٠px من عرض الأرقام.
SCREEN_COLUMNS = (
    Column("key", "المفتاح", kind="text", align="start", width=160),
    Column("state", "الحالة", kind="text", align="start", width=90),
    Column("left", "sales", kind="number", money=True),
    Column("right", "purchases", kind="number", money=True),
    Column("difference", "الفرق", kind="number", money=True, signed=True),
    Column("where", "مكان", kind="text", align="start", width=140),
    Column("warning", "تحذير", kind="text", align="start", width=320),
)

SCREEN_ROW = {
    "key": "F-1 · شركة النيل",
    "state": "متطابق",
    "left": 999999999.99,
    "right": -51981.0,
    "difference": 999999999.99,
    "where": "صفحة 1",
    "warning": "الخلايا مش متطابقة",
}


def _screen(width: int) -> DataTable:
    """The cross-source grid at a window width, laid out and shown."""
    table = DataTable(SCREEN_COLUMNS, [SCREEN_ROW], "light")
    table.resize(width, 500)
    table.show()
    QApplication.processEvents()
    QApplication.processEvents()
    return table


def _money_widths(table: DataTable) -> list[int]:
    header = table.view.horizontalHeader()
    return [header.sectionSize(index) for index in (2, 3, 4)]


def _widest_amount_pixels(table: DataTable) -> int:
    """أوسع مبلغ في العمود، بالبكسل، بخط الخلية اللي بيترسم بيه فعلا.

    الرقم هنا بيتقاس بخط الشاشة الحقيقي مش بخط افتراضي: الحارس القديم كان
    بيثبّت `>= 100` بكسل، وده بيعدّي على خط Sans Serif (الأرضية 111) وبيفشل
    على خط التطبيق Tajawal (الأرضية 93) — يعني كان بيقيس الخط اللي الجهاز
    لاقاه، مش اللي محمد بيشوفه.
    """
    font = QFont(table.view.font())
    font.setPixelSize(int(data_table.design.font_size("base")))
    font.setFeature(QFont.Tag("tnum"), 1)
    metrics = QFontMetrics(font)
    return max(
        metrics.horizontalAdvance(format_amount(value))
        for value in (999_999_999.99, -999_999_999.99)
    )


def test_a_money_column_never_squeezes_below_its_widest_amount() -> None:
    """عمود المبلغ بيقف عند حد أدنى، والجدول بيتحرك أفقيًا بدل ما يعصر الرقم.

    عند 900px مع عمود التحذير كان عمود المبلغ بينزل لـ٥٢px، وأوسع رقم محتاج
    أكتر من كده: مبلغ مقصوص في برنامج محاسب = مبلغ غلط. الشرط بقى مقاس بالخط
    الحقيقي، فبيمسك العيب على أي خط وعلى أي مقاس.
    """
    table = _screen(900)
    try:
        widest = _widest_amount_pixels(table)
        assert min(_money_widths(table)) >= widest, (_money_widths(table), widest)
        assert table.view.horizontalScrollBar().maximum() > 0
    finally:
        table.close()


def test_a_wide_window_still_shares_the_width_out() -> None:
    """الشبكة الواسعة بتفضل مالية بعرضها، مش واقفة عند الحد الأدنى."""
    wide = _screen(1366)
    try:
        assert min(_money_widths(wide)) > 150, _money_widths(wide)
        assert wide.view.horizontalScrollBar().maximum() == 0
    finally:
        wide.close()


def test_the_amount_column_widens_back_when_the_window_grows() -> None:
    """نافذة صغّرت وبعدين كبّرت: العمود بيرجع ياخد مكانه، مش بيفضل مضغوط."""
    table = _screen(900)
    try:
        narrow = min(_money_widths(table))
        table.resize(1366, 500)
        QApplication.processEvents()
        QApplication.processEvents()
        assert min(_money_widths(table)) > narrow, _money_widths(table)
    finally:
        table.close()


def test_format_number_and_percent_show_a_dash_for_a_value_nobody_computed() -> None:
    """العدد والنسبة زي المبلغ: قيمة ما اتحسبتش بتطلع `—`، مش `nan` ولا `inf`.

    العيب كان في نفس العيلة اللي `format_amount` اتصلحت فيها: `nan` بيتطبع في
    خانة رقمية والقارئ بيقراه رقم، و`float(Decimal("sNaN"))` بيرمي `ValueError`
    قبل أي فحص.
    """
    for missing in (
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        float("nan"),
        float("-inf"),
    ):
        assert format_number(missing) == DASH, missing
        assert format_percent(missing) == DASH, missing
    # والقيم الحقيقية ما اتغيرتش.
    assert format_number(1234) == "1,234"
    assert format_number(Decimal("-1234.5")) == "-1,234.5"
    # نص لفوق، زي كل تقريب تاني في البرنامج: القاعدة في `_rounded`
    # (`format/numbers.py`) هي `ROUND_HALF_UP`، و`test_format_numbers.py`
    # هو المرجع. `0.2%` هنا كان بيفترض `HALF_EVEN`، وده كان بيخلّي نفس المبلغ
    # يطلع قرش مختلف عن Odoo (DF-32).
    assert format_percent(0.25) == "0.3%"


def test_a_value_nobody_computed_is_a_dash_not_a_crash() -> None:
    """NaN وsNaN و±Infinity بترسم `—`، مش `InvalidOperation` في وسط الشاشة.

    `abs()` و`copy_abs()` مش زي بعض على `sNaN`: `copy_abs` عملية quiet، و`abs`
    بتـsignal. عشان كده `signed_amount` بتنادي `copy_abs` على `Decimal`، و`format_amount`
    بترجّع `DASH` لأي قيمة مش منتهية قبل ما تقرّب أو تقارن.
    """
    assert data_table.signed_amount(Decimal("NaN")) == DASH
    assert data_table.signed_amount(Decimal("-Infinity")) == DASH
    assert data_table.signed_amount(Decimal("sNaN")) == DASH


def test_a_decimal_and_a_float_take_the_same_route() -> None:
    """نفس المبلغ بنوعين مختلفين لازم يوصل للشاشة بنفس النص."""
    assert data_table.signed_amount(Decimal("-250.75")) == data_table.signed_amount(-250.75)
    assert data_table.signed_amount(Decimal("250.75")) == data_table.signed_amount(250.75)


def test_format_amount_shows_a_dash_for_a_value_nobody_computed() -> None:
    """الحارس في `format_amount` نفسها، مش في شاشة واحدة بس."""
    assert format_amount(Decimal("NaN")) == DASH
    assert format_amount(Decimal("-Infinity")) == DASH
    assert format_amount(float("nan")) == DASH
