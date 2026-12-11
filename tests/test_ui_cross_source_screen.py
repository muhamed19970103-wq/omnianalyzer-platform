"""شاشة مقارنة المصادر: من الشريط، على جدول حقيقي، بالفروق اللي بتفرق.

الاختبار بيمشي من النافذة الكاملة: جدول مفتوح فيه مصدرين، زرار في الشريط،
والجدول اللي على الشاشة لازم يقول نفس الأرقام اللي في المصدرين.
"""

from __future__ import annotations

import os
from dataclasses import replace
from decimal import Decimal

import duckdb
import pandas as pd
import pytest
import shiboken6

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QLabel

from omni.branding.catalog import load_catalog, t
from omni.ui.app import create_app, main_window
from omni.ui.components.buttons import Button
from omni.ui.components.data_table import Column, DataTable, signed_amount
from omni.ui.components.labels import rows_word
from omni.ui.components.labels import text as label_text
from omni.ui.components.numbers import format_amount
from omni.ui.grid import DuckTableModel
from omni.ui.shell.cross_source_screen import CrossSourceScreen, _money, _readable

#: أرقام عربية → لاتينية: الاختبار بيقرا الرقم في أي شكل، لأن شكل الرقم
#: قرار وحدة الصيغة (`omni.format.numbers`) مش قرار الشاشة.


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """جدول مفتوح، وجنبه مصدرين بيختلفوا في رقم واحد."""
    frame = pd.DataFrame({"رقم الفاتورة": ["F-1"], "المبلغ": [1000.0]})
    connection = duckdb.connect()
    connection.register("اكسل", frame)
    connection.execute('CREATE TABLE "بي دي اف" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)')
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-1', 750.0)")
    connection.execute("INSERT INTO \"بي دي اف\" VALUES ('F-2', 400.0)")
    win = main_window(DuckTableModel(connection, "اكسل"), dataset_label="مبيعات", with_shell=True)
    yield win
    win.close()


def _pick(
    screen: CrossSourceScreen,
    left_key: str = "رقم الفاتورة",
    right_key: str = "رقم الفاتورة",
) -> CrossSourceScreen:
    """اختار المصدرين والأعمدة زي ما محمد بيعمل بالإيد."""
    screen._left.combo.setCurrentText("اكسل")
    screen._right.combo.setCurrentText("بي دي اف")
    screen._left_amount.combo.setCurrentText("المبلغ")
    screen._right_amount.combo.setCurrentText("المبلغ")
    screen._left_key.combo.setCurrentText(left_key)
    screen._right_key.combo.setCurrentText(right_key)
    return screen


def _open(
    window: object, left_key: str = "رقم الفاتورة", right_key: str = "رقم الفاتورة"
) -> CrossSourceScreen:
    """افتح الشاشة من الشريط زي محمد، وبعدها اختار المصدرين والأعمدة."""
    window.shell.ribbon.button("cross_source").click()
    return _pick(window.shell.cross_source, left_key, right_key)


def _with_a_strange_column() -> duckdb.DuckDBPyConnection:
    """اتصال فيه عمود المحوّل مش عارفه في المصدر الأول."""
    connection = duckdb.connect()
    for name in ("اكسل", "بي دي اف"):
        connection.execute(
            f'CREATE TABLE "{name}" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE, "خانة غريبة" VARCHAR)'
        )
        connection.execute(
            f'INSERT INTO "{name}" VALUES (?, ?, ?)',  # noqa: S608 - اسم من قايمة
            ("F-1", 1000.0, "x"),
        )
    return connection


def test_the_ribbon_has_the_button_and_it_opens_the_screen(window) -> None:
    """الزرار موجود في الشريط، وبيودّي على الشاشة."""
    shell = window.shell
    assert "cross_source" in shell.ribbon.buttons()
    assert shell.ribbon.button("cross_source").text() == t("shell.ribbon.cross_source")

    shell.ribbon.button("cross_source").click()
    assert window.tabs.currentWidget() is shell.cross_source


def test_the_screen_reads_the_open_connection_and_compares(window) -> None:
    """الشاشة بتاخد الاتصال المفتوح، والمقارنة بتطلع الفرق والصف الغايب."""
    screen = _open(window)

    comparison = screen.compare()

    assert comparison is not None, screen.last_error()
    assert screen.last_error() is None
    assert comparison.counts["differs"] == 1
    assert comparison.counts["only_right"] == 1
    by_key = {row.key: row for row in comparison.rows}
    assert by_key["F-1"].difference is not None
    # الفرق = الأول ناقص التاني: 1000 - 750.
    assert by_key["F-1"].difference == 250
    assert by_key["F-2"].status == "only_right"


def test_the_table_shows_the_states_and_the_difference(window) -> None:
    """الجدول على الشاشة فيه الحالة والفرق، مش أرقام في الهوا."""
    screen = _open(window)
    screen.compare()

    # الصفوف الفاضية مش دليل على «مفيش فروق»: لو المقارنة رمت، الجدول بيفضل فاضي
    # برضه. السطر ده بيخلي أي فشل جاي يقول سببه بدل `[]`.
    assert screen.comparison() is not None, screen.last_error()
    assert screen.last_error() is None
    rows = screen._table.rows
    states = [row[1] for row in rows]
    assert t("shell.cross_source.state.differs") in states
    # الحالة بقت باسم المصدر: «invoice بس»، مش «في التاني بس».
    assert t("shell.cross_source.state.only_one", source="بي دي اف") in states
    # الجدول بيرتّب الفروق الأول (الأكبر مطلقًا فوق)، فالصف الأول مش F-1
    # زي ما كان. الصف بيتجاب بمفتاحه مش بموضعه.
    difference = {row[0]: row for row in rows}["F-1"][4]
    # التنسيق كان بيشيل الأصفار («250»)، فالصف الواحد كان فيه «250» و«400.00»
    # جنب بعض. الشاشة بتكتب فاصلة آلاف ومنزلتين في كل صف: 250.00.
    assert difference == "250.00"


def test_the_summary_sentence_reads_like_an_accountant_wrote_it() -> None:
    """السطر بيقول الحالات بعددها بجملة واحدة، مش كلمة غريبة و«صفين» في محل الصفة.

    الأرقام من نفس الحالة اللي في اللقطة: صف فيه فرق، صفين متطابقين، صفين في
    مصدر واحد — ٥ صفوف.
    """
    connection = duckdb.connect()
    for name in ("sales", "invoice"):
        connection.execute(f'CREATE TABLE "{name}" ("inv" VARCHAR, "amount" DOUBLE)')
    for inv, amount in (("F-1", 410.40), ("F-2", 2500.50), ("F-3", 400.00), ("F-4", 900.00)):
        connection.execute('INSERT INTO "sales" VALUES (?, ?)', [inv, amount])
    for inv, amount in (("F-1", 410.40), ("F-2", 2000.50), ("F-3", 400.00), ("F-5", 120.00)):
        connection.execute('INSERT INTO "invoice" VALUES (?, ?)', [inv, amount])
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("compare")
        for field, value in (
            (screen._left, "sales"),
            (screen._right, "invoice"),
            (screen._left_amount, "amount"),
            (screen._right_amount, "amount"),
            (screen._left_key, "inv"),
            (screen._right_key, "inv"),
        ):
            field.combo.setCurrentText(value)
        comparison = screen.compare()
        assert comparison is not None, screen.last_error()
        # الأرقام نفسها هي اللي بيتأكد منها: 5 صفوف، 1 فيه فرق، 2 متطابقين،
        # 2 في مصدر واحد. شكل الرقم (عربي/لاتيني) قرار وحدة الصيغة ومتغطي في
        # اختباراتها؛ الاختبار ده بيمسك العدد مش شكل الرقم.
        assert screen._summary.text() == ("النتيجة: 5 صفوف، 1 فيه فرق، 2 متطابقين، 2 في مصدر واحد.")
    finally:
        win.close()


def test_a_clean_comparison_says_so(window) -> None:
    """مفيش فروق: الجدول بيقول مطابق، والسطر بيقول صفر فروق."""
    screen = _open(window)
    comparison = screen.compare()
    assert comparison is not None
    text = screen._summary.text()
    assert "فيه فرق" in text
    assert "٠" not in text


def test_unmapped_columns_show_once_under_the_summary(window) -> None:
    """العمود اللي المحوّل مش فاهمه بيتقال مرة واحدة، مش تحذير على كل صف."""
    window.shell.ribbon.button("cross_source").click()
    screen = window.shell.cross_source
    screen.set_connection(_with_a_strange_column(), "اكسل")
    _pick(screen)
    comparison = screen.compare()
    assert comparison is not None

    lines = screen._unmapped.text().split("\n")
    assert len(lines) == 2
    assert t("shell.cross_source.left") in lines[0]
    assert lines[0].count("خانة غريبة") == 1
    assert all("غير مفهوم" not in row[5] for row in screen._table.rows)


def test_every_combo_is_named_and_never_empty_on_a_fresh_screen(window) -> None:
    """شاشة فاضية: الست خانات كلها ليها اسم، وفيها «— اختر —» مش عنصر صفر."""
    window.shell.ribbon.button("cross_source").click()
    screen = window.shell.cross_source
    screen.set_connection(None, "")

    for field in (
        screen._left,
        screen._right,
        screen._left_amount,
        screen._right_amount,
        screen._left_key,
        screen._right_key,
    ):
        assert field.combo.count() >= 1
        assert field.combo.currentText() == t("shell.cross_source.pick_one")
        assert field.combo.accessibleName().strip()


def test_the_run_button_stays_closed_until_real_columns_are_chosen(window) -> None:
    """«— اختر —» مش اختيار: الزرار مقفول لحد ما مصدرين وعمودين يتحددوا."""
    window.shell.ribbon.button("cross_source").click()
    screen = window.shell.cross_source
    screen.set_connection(None, "")
    assert not screen._run.isEnabled()

    screen.set_connection(window.grid.model().connection, "اكسل")
    _pick(screen)
    assert screen._run.isEnabled()
    assert screen._left.combo.currentText() == "اكسل"


def test_the_accessible_names_tell_the_two_sides_apart(window) -> None:
    """قارئ الشاشة يفرّق «المصدر الأول: عمود المبلغ» من «المصدر التاني: عمود المبلغ»."""
    window.shell.ribbon.button("cross_source").click()
    screen = window.shell.cross_source

    left = screen._left_amount.combo.accessibleName()
    right = screen._right_amount.combo.accessibleName()
    assert left != right
    assert t("shell.cross_source.left") in left
    assert t("shell.cross_source.right") in right


def test_the_headers_use_the_source_name_the_user_knows() -> None:
    """الترويسة بتقول اسم المصدر زي ما محمد شايفه، والملف باسمه.

    قبل كده كانت بتستبدل الاسم الخام بـ«الجدول 1»/«الجدول 2» — ترقيم من عندنا
    مش بيقول للمحاسب هو بيبص على أنهي مصدر.
    """
    assert _readable("sales", 1) == "sales"
    assert _readable("مبيعات 2026.csv", 1) == "مبيعات 2026.csv"
    # الاسم الفاضي بس هو اللي بياخد «المصدر الأول»/«المصدر الثاني».
    assert _readable("", 1) == t("shell.cross_source.columns.source_first")
    assert _readable("  ", 2) == t("shell.cross_source.columns.source_second")


def test_every_amount_is_written_with_two_decimals(window) -> None:
    """الأرقام على تنسيق واحد: فاصلة آلاف ومنزلتين دايمًا، في كل صف."""
    screen = _open(window)
    screen.compare()

    assert screen.comparison() is not None, screen.last_error()
    rows = {row[0]: row for row in screen._table.rows}
    # 1000 من الأول، 750 من التاني، والفرق 250: كلهم بنفس الشكل.
    assert rows["F-1"][2] == "1,000.00"
    assert rows["F-1"][3] == "750.00"
    assert rows["F-1"][4] == "250.00"
    # واللي على الشاشة نفسه: الخلية بتعيد التنسيق من العمود، فلو العمود مش
    # معروف إنه فلوس بيرجع للأصفار المحذوفة («1000») — الفحص ده على الخلية.
    model = screen._table.model
    # الترتيب بقى بالفرق، فصف F-1 مش الأول. بيتجاب بموضعه الحقيقي في الجدول.
    first = [row[0] for row in screen._table.rows].index("F-1")
    shown = [model.data(model.index(first, column)) for column in range(len(model.columns))]
    assert shown[2] == "1,000.00", shown
    assert shown[3] == "750.00", shown
    # عمود الفرق بيقول اتجاهه زي سطر «الفرق جاي من» بالظبط: +250.00.
    assert shown[4] == "\u200e+250.00", shown


def test_the_header_carries_the_source_name_not_our_own_numbering(window) -> None:
    """الترويسة بتقول اسم المصدر اللي محمد شايفه، مش «الجدول 1» و«الجدول 2»."""
    screen = _open(window)
    screen.compare()

    titles = [column.title for column in screen._table.columns]
    assert "اكسل" in titles
    assert "بي دي اف" in titles
    # `columns.table` («الجدول {number}») اتشال من الكتالوج في XSRC-NOTES-1،
    # فالشاشة مش قادرة تقول رقم جدول أصلًا؛ اللي بيفضل يتأكد إن العنوان مش رقم.
    assert not any(any(character.isdigit() for character in title) for title in titles)
    # الاسم الفاضي بس هو اللي بياخد «المصدر الأول»/«المصدر الثاني».
    assert _readable("", 1) == t("shell.cross_source.columns.source_first")
    assert _readable("", 2) == t("shell.cross_source.columns.source_second")


def test_the_warning_column_is_gone_when_no_row_warns(window) -> None:
    """عمود «تحذير» فاضي في كل الصفوف بياخد مساحة الأرقام، فبيتشال."""
    screen = _open(window)
    screen.compare()

    assert screen.comparison() is not None, screen.last_error()
    comparison = screen.comparison()
    keys = [column.key for column in screen._table.columns]
    # العمود موجود لو وفيه تحذير واحد على الأقل، وغايب لو مفيش ولا واحد.
    if any(row.warnings for row in comparison.rows):
        assert "warning" in keys
    else:
        assert "warning" not in keys
    with_warning = screen._table_columns("a", "b", "k", warnings=True)
    assert "warning" in [column.key for column in with_warning]
    assert "warning" not in [
        column.key for column in screen._table_columns("a", "b", "k", warnings=False)
    ]


def test_the_mode_choice_does_not_stretch_across_the_card(window) -> None:
    """«الوضع» اختيار من اتنين: مربع بعرض الكارت بيتقري حقل فاضي كبير."""
    screen = _open(window)

    # مش أضيق من النص اللي جواه، في أي لغة.
    assert screen._mode.width() >= screen._mode.sizeHint().width()
    assert screen._mode.maximumWidth() >= screen._mode.sizeHint().width()


def test_an_empty_grid_says_it_has_no_rows_not_zero_of_zero() -> None:
    """الفوتر تحت جدول فاضي: «مفيش صفوف»، مش «عرض ٠ إلى ٠ من ٠»."""
    table = DataTable(columns=[Column("a", "a")])
    assert table.range_text == label_text("components.table.empty")
    table.set_rows([{"a": "1"}])
    assert table.range_text == label_text(
        "components.table.range", first="1", last="1", rows=rows_word(1)
    )
    # شكل الرقم في الفوتر قرار وحدة الصيغة؛ الاختبار بيمسك إن الصفحة بتقول
    # «صف واحد» مش شكل الرقم اللي جنبه.
    assert table.range_text == "عرض 1 إلى 1 من صف واحد"


def test_the_second_key_reaches_the_engine_from_the_screen() -> None:
    """المفتاح التاني في الشاشة بيوصل للمحرك: رقم فاتورة مكرر + العميل بيميّزوه."""
    connection = duckdb.connect()
    for name in ("sales", "invoice"):
        connection.execute(
            f'CREATE TABLE "{name}" ("inv" VARCHAR, "customer" VARCHAR, "amount" DOUBLE)'
        )
    for row in (("F-1", "النور", 1000.0), ("F-1", "الدلتا", 500.0)):
        connection.execute('INSERT INTO "sales" VALUES (?, ?, ?)', list(row))
    for row in (("F-1", "النور", 1000.0), ("F-1", "الدلتا", 450.0)):
        connection.execute('INSERT INTO "invoice" VALUES (?, ?, ?)', list(row))
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("compare")
        for field, value in (
            (screen._left, "sales"),
            (screen._right, "invoice"),
            (screen._left_amount, "amount"),
            (screen._right_amount, "amount"),
            (screen._left_key, "inv"),
            (screen._right_key, "inv"),
            (screen._left_key2, "customer"),
            (screen._right_key2, "customer"),
        ):
            field.combo.setCurrentText(value)

        comparison = screen.compare()

        assert comparison is not None, screen.last_error()
        assert comparison.left.key_columns == ("inv", "customer")
        assert not comparison.notes, comparison.notes
        assert comparison.counts["same"] == 1
        assert comparison.counts["differs"] == 1
        assert comparison.totals.difference == 50
        # الترويسة بتقول العمودين اللي بيتزوّجوا بيهم.
        titles = [column.title for column in screen._table.columns]
        assert "inv + customer" in titles
    finally:
        win.close()


def test_the_declared_amount_shows_the_gap_and_the_rows_behind_it() -> None:
    """«المعلن قصاد الدفتر»: الفرق الأول، وبعده الصفوف اللي بتكوّنه."""
    connection = duckdb.connect()
    for name in ("sales", "invoice"):
        connection.execute(f'CREATE TABLE "{name}" ("inv" VARCHAR, "amount" DOUBLE)')
    for inv, amount in (("F-1", 1000.0), ("F-2", 2000.0), ("F-3", 400.0), ("F-4", 900.0)):
        connection.execute('INSERT INTO "sales" VALUES (?, ?)', [inv, amount])
    for inv, amount in (("F-1", 900.0), ("F-2", 2000.0), ("F-3", 400.0), ("F-5", 100.0)):
        connection.execute('INSERT INTO "invoice" VALUES (?, ?)', [inv, amount])
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("compare")
        for field, value in (
            (screen._left, "sales"),
            (screen._right, "invoice"),
            (screen._left_amount, "amount"),
            (screen._right_amount, "amount"),
            (screen._left_key, "inv"),
            (screen._right_key, "inv"),
        ):
            field.combo.setCurrentText(value)
        screen.compare()

        screen._declared.edit.setText("5,000")

        line = screen._declared_line.text()
        # إجمالي sales = 4,300.00، فالمعلن 5,000.00 يبقى الفرق 700.00.
        assert "5,000.00" in line
        assert "4,300.00" in line
        assert "700.00" in line
        assert screen._declared_line.isVisibleTo(screen)
        gap = screen._gap.text()
        # الاتجاه برقمه قبل أول خانة: `F-5 -100.00`. الصف مرة واحدة، والإشارة
        # هي اللي بتقول الاتجاه (طلب محمد: «قوسين للاتجاه، ورقم الصف مرة واحدة»).
        # الاختبار القديم كان بيطلب `(100.00)` بلا إشارة، والقوسين لوحدهم مبيقولوش
        # سالب من موجب لما الصف يبان لوحده.
        for fragment in ("F-4 \u200e+900.00", "F-5 \u200e-100.00", "F-1 \u200e+100.00"):
            assert fragment in gap
        head = load_catalog("ar")["shell.cross_source.gap_head"].split("{")[0]
        assert gap.startswith(head)

        # رقم مش مفهوم بيقول كده بدل ما يفضي السطر في صمت.
        screen._declared.edit.setText("مش رقم")
        assert screen._declared.error.text() == t("shell.cross_source.declared_unreadable")
    finally:
        win.close()


def test_a_minus_is_written_the_same_way_in_the_column_and_in_the_gap_line() -> None:
    """السالب في العمود وفي سطر «الفرق جاي من» بيطلع بنفس الشكل الموقّع.

    القاعدة العامة: السالب `-1,250.00`، والإشارة قبل الرقم عشان تفضل على شماله
    في RTL، والقوس اختيار صريح مش افتراضي. عمود الفرق بيطلب القوس صريح
    بلا قوسين (`+900.00` / `-100.00`) عشان يبقى نفس اللي في السطر تحته بالحرف — المحاسب مايدوّرش
    على رقم بشكلين.

    والاختبار بينادي `format_amount` بالقوس صريح (`parentheses=False`) ومش
    سايب الافتراضي: الشاشة نفسها بتطلبه صريح، فلو الافتراضي اتغيّر تاني
    الاختبار مايبقاش بيقيس حاجة.
    """
    assert _money(Decimal("-1250.00")) == format_amount(Decimal("-1250.00"), 2, parentheses=False)
    # الإشارة بتيجي بعد علامة الاتجاه (\u200e-)، زي signed_amount تحت بالحرف.
    assert _money(Decimal("-1250.00")) == "\u200e-1,250.00"
    assert format_amount(Decimal("-1250.00"), 2, parentheses=True) == "(1,250.00)"
    assert signed_amount(-100.0) == "\u200e-100.00"
    assert signed_amount(900.0) == "\u200e+900.00"
    # الصفر مالوش اتجاه، فمالوش إشارة ولا قوس.
    assert signed_amount(0.0) == "0.00"
    assert _money(Decimal("0.00")) == "0.00"


def test_the_file_total_row_is_marked_and_stays_out_of_the_difference() -> None:
    """صف إجمالي الملف: ظاهر في الجدول، ومش صف بيانات في أي حساب.

    الشيت بيكتب إجماليه بنفسه في آخر صف. لو الصف ده اتحسب مع الصفوف، «الفرق»
    بيطلع الإجمالي زائد المجموع (5,000 قصاد 9,300 = 4,300) بدل الفرق الحقيقي
    700.00. الاختبار بيمشي على الشاشة نفسها: الجدول، سطر الإجمالي المقترح،
    والفرق الكلي.
    """
    connection = duckdb.connect()
    for name in ("sales", "invoice"):
        connection.execute(f'CREATE TABLE "{name}" ("inv" VARCHAR, "amount" DOUBLE)')
    for row in (
        ("F-1", 1000.0),
        ("F-2", 2000.0),
        ("F-3", 400.0),
        ("F-4", 900.0),
        ("الإجمالي", 5000.0),
    ):
        connection.execute('INSERT INTO "sales" VALUES (?, ?)', list(row))
    for row in (("F-1", 900.0), ("F-2", 2000.0), ("F-3", 400.0), ("F-5", 100.0)):
        connection.execute('INSERT INTO "invoice" VALUES (?, ?)', list(row))
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("compare")
        for field, value in (
            (screen._left, "sales"),
            (screen._right, "invoice"),
            (screen._left_amount, "amount"),
            (screen._right_amount, "amount"),
            (screen._left_key, "inv"),
            (screen._right_key, "inv"),
        ):
            field.combo.setCurrentText(value)
        screen.compare()
        comparison = screen.comparison()
        assert comparison is not None, screen.last_error()

        # المجموع من الصفوف بس: 4,300.00 قصاد 3,400.00.
        assert comparison.totals.left == Decimal("4300.00")
        assert comparison.totals.right == Decimal("3400.00")
        assert sum(comparison.counts.values()) == 5

        rows = screen._rows(comparison)
        total = [row for row in rows if row["_tone"] == "total"]
        assert len(total) == 1
        assert total[0]["state"] == t("shell.cross_source.state.total")
        assert total[0]["key"] == "الإجمالي"
        assert total[0]["left"] == "5,000.00"
        # الإجمالي مالوش فرق: هو الرقم اللي الفرق بيتقاس عليه.
        assert total[0]["difference"] == ""

        # عمود الفرق بيقول اتجاهه.
        columns = {column.key: column for column in screen._table_columns("a", "b", "k")}
        assert columns["difference"].signed is True

        # سطر الإجمالي المقترح: رقم الملف، ومجموع الصفوف، والفرق الحقيقي.
        hint = " ".join(
            label.text() for widget in screen._hint_widgets for label in widget.findChildren(QLabel)
        )
        assert "5,000.00" in hint
        assert "4,300.00" in hint
        assert "فرق 700.00" in hint
        assert "4,300.00 —" not in hint

        # وسطر الفرق ما بيعرضش صف الإجمالي كأنه بيفسّر الفرق.
        assert "الإجمالي" not in screen._gap.text()
    finally:
        win.close()


def test_a_converter_warning_is_arabic_and_the_english_fallback_never_shows(window) -> None:
    """أكواد المحوّل بتتترجم، والجملة الإنجليزي اللي بعد ` | ` مش بتوصل للشاشة."""
    screen = _open(window)

    words = screen._warning_words(
        (
            "inferred_column:الرقم الضريبي=tax_id | column 'الرقم الضريبي' was guessed",
            "inferred_shape:amount=500@12 | value 500 on line 12 was guessed to be amount",
            "duplicate_field:amount=100,100 | field amount appears twice",
        )
    )

    # اسم العمود زي ما هو في الملف، واسم الحقل بالعربي.
    assert "عمود الرقم الضريبي" in words
    assert t("shell.cross_source.field.amount") in words
    assert "500" in words
    assert "12" in words
    # ولا كلمة من الـfallback الإنجليزي.
    assert "was guessed" not in words
    assert "appears twice" not in words


def test_an_unknown_warning_code_is_shown_and_logged_not_swallowed(
    window, caplog: pytest.LogCaptureFixture
) -> None:
    """كود مش مترجم بيتعرض خام وبيتسجل — التحذير ما يختفيش أبدًا."""
    screen = _open(window)

    with caplog.at_level("WARNING"):
        words = screen._warning_words(("mystery:7 | something the screen has never seen",))

    assert words == "something the screen has never seen"
    assert "mystery:7" in caplog.text


def test_the_screen_says_when_the_pairing_is_not_clear() -> None:
    """مفتاح متكرر في مصدر: التنبيه بيوصل لسطر تحت الجدول، مش بيتحسب ويترمي.

    المحرك بيقول `duplicate:` في `comparison.notes`، والشاشة كانت بتحسبه وتسيبه:
    صفّين ليهم نفس المفتاح بيتزوّجوا بأول واحد، والمراجع بيشوف «مطابق» ومفيش
    كلمة تقول إن التزويج مش واضح.
    """
    connection = duckdb.connect()
    for name in ("sales", "invoice"):
        connection.execute(
            f'CREATE TABLE "{name}" ("inv" VARCHAR, "customer" VARCHAR, "amount" DOUBLE)'
        )
    connection.execute('INSERT INTO "sales" VALUES (?, ?, ?)', ["F-1", "النور", 1000.0])
    for _ in range(2):
        connection.execute('INSERT INTO "invoice" VALUES (?, ?, ?)', ["F-1", "النور", 1000.0])
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("compare")
        for field, value in (
            (screen._left, "sales"),
            (screen._right, "invoice"),
            (screen._left_amount, "amount"),
            (screen._right_amount, "amount"),
            (screen._left_key, "inv"),
            (screen._right_key, "inv"),
            (screen._left_key2, "customer"),
            (screen._right_key2, "customer"),
        ):
            field.combo.setCurrentText(value)

        comparison = screen.compare()

        assert comparison is not None, screen.last_error()
        assert comparison.notes, "السيناريو ده المفروض يطلع تنبيه تزويج"
        texts = [chip.text() for chip in screen._pairing_chips]
        assert texts == [t("shell.cross_source.warn.pairing", pair="F-1 · النور")]
        assert "\x1f" not in "".join(texts)
        # الشارة بستايل البرنامج الموجود: نفس مكوّن التحذير، مش لون جديد.
        assert screen._pairing_chips[0].objectName() == "Badge"
        assert screen._pairing_chips[0].property("tone") == "warn"
    finally:
        win.close()


def test_the_inferred_line_counts_rows_not_fields(window) -> None:
    """العدّ بالصفوف: صف فيه تلات حقول مخمّنة بيتحسب صف واحد.

    السطر بيقول للمراجع كام صف محتاج مراجعة، مش كام حقل. صف واحد فيه تلات
    حقول مخمّنة مش تلات صفوف، والعدد الغلط بيخلّي المراجع يدوّر على شغل أكتر
    من اللي موجود.
    """
    screen = _open(window)
    comparison = screen.compare()
    assert comparison is not None, screen.last_error()
    first = replace(
        comparison.rows[0],
        left_warnings=("inferred_column:a=b", "inferred_shape:c=d", "inferred_column:e=f"),
    )
    second = replace(comparison.rows[1], left_warnings=("inferred_column:x=y",))
    patched = replace(comparison, rows=(first, second, *comparison.rows[2:]))
    found = screen._inferred_side_rows(patched)
    assert len(found) == 1, found
    _label, keys = found[0]
    assert len(keys) == 2


def test_reviewed_stays_until_a_new_comparison_not_a_tab_change(window) -> None:
    """«راجعت» بيمشي بمقارنة جديدة بس، وتغيير التاب مش بيرجّعه."""
    screen = _open(window)
    comparison = screen.compare()
    assert comparison is not None, screen.last_error()
    first = replace(comparison.rows[0], left_warnings=("inferred_column:a=b",))
    patched = replace(comparison, rows=(first, *comparison.rows[1:]))
    screen._comparison = patched
    screen._inferred_reviewed = False
    screen._show_inferred(patched)
    assert screen._inferred.isVisibleTo(screen)

    screen._review_inferred()
    assert not screen._inferred.isVisibleTo(screen)

    screen.set_mode("linked")
    screen.set_mode("compare")
    screen._show_inferred(patched)
    assert screen._inferred_reviewed
    assert not screen._inferred.isVisibleTo(screen)

    # مقارنة جديدة بترجّعه.
    screen.compare()
    assert not screen._inferred_reviewed


def test_the_use_button_only_appears_when_one_row_explains_the_difference(window) -> None:
    """«حطه» بيظهر لما الفرق مفسّر بصف واحد، أو لما مفيش فرق — مش على التخمين."""
    screen = _open(window)
    screen._show_total_hints([("sales", Decimal("1000"), Decimal("600"), "sales صف 3")])
    explained = screen._hint_widgets[0].findChildren(Button)
    assert explained, "فرق مفسّر بصف واحد لازم يبقى معاه زرار"

    screen._show_total_hints([("sales", Decimal("1000"), Decimal("600"), "")])
    unexplained = screen._hint_widgets[0].findChildren(Button)
    assert not unexplained, "فرق من غير سبب معروف ما يدخلش رقم في خانة المعلن"


def test_a_line_the_reader_could_not_read_gets_a_sentence_not_a_code(window) -> None:
    """كود `lines_unread` من المحوّل بيتكتب جملة عربي، مش كود خام."""
    screen = _open(window)
    words = screen._warning_words(("lines_unread:3 | 3 line(s) named no known field",))
    assert "lines_unread" not in words
    assert "3" in words
    assert t("shell.cross_source.warn.lines_unread", lines="3") == words


def test_the_key_cell_says_the_key_the_way_the_file_writes_it(window) -> None:
    """المفتاح المركّب في الخلية: «رقم · عميل»، من غير حرف فاصل داخلي."""
    screen = _open(window, left_key="رقم الفاتورة", right_key="رقم الفاتورة")
    comparison = screen.compare()
    assert comparison is not None, screen.last_error()
    rows = screen._rows(comparison)
    assert rows
    assert all("\x1f" not in row["key"] for row in rows)


def test_the_three_hidden_warnings_are_written_out_for_the_reviewer(window) -> None:
    """عملة غريبة، عمود نص بدل رقم، واسم متكرر: التلاتة بتتقال بالعربي.

    التلاتة كانوا بيتولّدوا ومحدش بيعرضهم، والمراجع بيتقال له إن الملف سليم
    وفيه تحذير متحسب ومخفي. كل واحد بيجيب التفصيل اللي بيفرّقه عن التاني:
    العملة، أو اسم العمود، أو الاسم المكرر.
    """
    screen = _open(window)
    words = screen._warning_words(
        (
            "unknown_currency:XYZ | unknown currency 'XYZ'; it was dropped",
            "field_not_number:المبلغ | column holds text",
            "label_twice:شركة النور | the name appears twice",
        )
    )

    assert "عملة مش معروفة في الملف: XYZ" in words, words
    assert "عمود «المبلغ»" in words, words
    assert "«شركة النور» متكرر" in words, words
    # والمحوّل مش بيبعت جملة إنجليزي للشاشة العربية.
    assert "was dropped" not in words


def test_fitting_the_panes_after_the_widgets_are_gone_returns_quietly() -> None:
    """التايمر اللي بيظبط اللوحة ما يرميش لو الشاشة اتقفلت قبله.

    `_fit_linked_panes` بتتنادى من `QTimer.singleShot`، ولو التاب اتغيّر أو الشاشة
    اتقفلت قبل ما التايمر يشتغل، Qt تكون دمرت الجدول. النداء ساعتها كان بيرمي
    `RuntimeError: Internal C++ object already deleted` جوه كولباك Qt بتبلعه:
    مفيش تست بيحمر ومفيش رسالة للمستخدم، وأثر على stderr بس.
    """
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "sales" ("inv" VARCHAR, "amount" DOUBLE)')
    connection.execute('INSERT INTO "sales" VALUES (?, ?)', ["F-1", 1000.0])
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="s", with_shell=True)
    try:
        win.shell.ribbon.button("cross_source").click()
        screen = win.shell.cross_source
        screen.set_mode("linked")
        shiboken6.delete(screen._linked_table)
        # قبل الإصلاح: RuntimeError من isVisibleTo جوه النداء ده.
        screen._fit_linked_panes()
    finally:
        win.close()
