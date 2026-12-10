"""مطابقة ض.ق.م الثلاثية على الشاشة: الدفاتر والإقرار والفواتير، فترة بفترة.

`fiscal.vat.reconcile_three_way` كان مكتوب ومفيش حد بينده عليه. الاختبار بيمشي من
الشاشة نفسها: تلات عروض في DuckDB، مصدر لكل واحد، ثم زرار «طابق». اللي بيتأكد
عليه: إن الجدول بيوري فترة لكل صف، وإن «مطابق» ما بتظهرش غير لما التلاتة
يتفقوا فعلًا، وإن مصدر ناقص أو فاضي ما بيتحولش لـ«مطابق».
"""

from __future__ import annotations

import os
from decimal import Decimal

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.ui.app import create_app
from omni.ui.shell.assurance_screen import AssuranceScreen, VatSource


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def _connection(ledger, filed, invoices) -> duckdb.DuckDBPyConnection:
    """اتصال فيه تلات جداول بنفس الشكل: فترة، صافي، ضريبة."""
    connection = duckdb.connect()
    for name, rows in (("ledger", ledger), ("filed", filed), ("invoices", invoices)):
        # أسماء الجداول جاية من الاختبار نفسه، مش من نص مستخدم.
        connection.execute(DDL.format(name))
        for row in rows:
            connection.execute(f'INSERT INTO "{name}" VALUES (?, ?, ?)', row)  # noqa: S608
    return connection


DDL = 'CREATE TABLE "{}" ("period" VARCHAR, "net" DOUBLE, "vat" DOUBLE)'

SOURCES = (
    VatSource(view="ledger", period_column="period", vat_column="vat", net_column="net"),
    VatSource(view="filed", period_column="period", vat_column="vat"),
    VatSource(view="invoices", period_column="period", vat_column="vat"),
)


def _screen(ledger, filed, invoices) -> AssuranceScreen:
    connection = _connection(ledger, filed, invoices)
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger")
    screen.set_vat_sources(*SOURCES)
    return screen


def test_three_sources_that_agree_say_so_per_period() -> None:
    """التلاتة متفقين: صف لكل فترة، فرق صفر، والحالة «مطابق»."""
    screen = _screen(
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
        [
            ("2026-01", 5000.0, 700.0),
            ("2026-01", 5000.0, 700.0),
            ("2026-02", 20000.0, 2800.0),
        ],
    )
    result = screen.run_vat_three_way()

    assert result is not None
    assert result.is_reconciled, [m.to_dict() for m in result.mismatches]
    rows = screen._vat_table.rows
    assert [row[0] for row in rows] == ["2026-01", "2026-02"]
    # الفواتير مجموعها 1,400 من صفين — الجدول بيوري المجموع مش آخر صف.
    assert rows[0][1:4] == ["1,400.00", "1,400.00", "1,400.00"]
    assert rows[0][4] == "0.00"
    assert rows[0][5] == t("shell.assurance.vat.ok")
    assert screen._vat_summary.text() == "التلات مصادر متطابقة على فترتين."
    # عمود الحالة لازم يرسم الكلمة: عمود `status` بيرسم شارات التطبيق المعروفة
    # بس، و«مطابق» بتطلع معاه خانة فاضية (شوفتها في لقطة الشاشة).
    assert screen._vat_table.model.columns[-1].kind == "text"
    assert not screen._vat_table.isHidden()


def test_a_difference_is_shown_with_its_amount_and_period() -> None:
    """فترة واحدة مختلفة: الفرق في صفها، والحالة «فرق»، والحصيلة بالعدد."""
    screen = _screen(
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2700.0)],
    )
    result = screen.run_vat_three_way()

    assert result is not None
    assert not result.is_reconciled
    rows = screen._vat_table.rows
    assert rows[0][4] == "0.00"
    assert rows[0][5] == t("shell.assurance.vat.ok")
    assert rows[1][2] == "2,800.00"
    assert rows[1][3] == "2,700.00"
    assert rows[1][4] == "100.00"
    assert rows[1][5] == t("shell.assurance.vat.diff")
    # فترة واحدة فيها فرق، مش زوجين: الدفاتر بتخالف مصدرين في نفس الفترة.
    assert len(result.mismatches) == 2
    # «فترة واحدة فيها فرق من فترتين» — مش «1 فترة … من 2 فترة».
    assert screen._vat_summary.text() == ("فترة واحدة فيها فرق من فترتين. الفرق في عمود «الفرق».")


def test_a_period_missing_from_one_source_is_not_a_zero() -> None:
    """فترة في الدفاتر ومش في الإقرار: فرق بكامل المبلغ، مش صفر."""
    screen = _screen(
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
        [("2026-01", 10000.0, 1400.0)],
        [("2026-01", 10000.0, 1400.0), ("2026-02", 20000.0, 2800.0)],
    )
    result = screen.run_vat_three_way()

    assert result is not None
    assert not result.is_reconciled
    rows = {row[0]: row for row in screen._vat_table.rows}
    assert rows["2026-02"][2] == "0.00"
    assert rows["2026-02"][4] == "2,800.00"
    assert rows["2026-02"][5] == t("shell.assurance.vat.diff")


def test_before_sources_are_set_the_screen_does_not_claim_agreement() -> None:
    """قبل تحديد المصادر: الزرار مقفول، والشاشة بتقول إنها مستنية — مش «مطابق»."""
    screen = AssuranceScreen("light")
    assert not screen._vat_run.isEnabled()
    assert screen._vat_summary.text() == t("shell.assurance.vat.empty")
    assert screen.run_vat_three_way() is None
    assert screen._vat_table.isHidden()


def test_empty_sources_say_the_run_failed_not_that_it_agrees() -> None:
    """تلات مصادر فاضية: المحرك بيرفض، والشاشة بتقول إنها ما اشتغلتش."""
    screen = _screen([], [], [])
    assert screen.run_vat_three_way() is None
    assert screen._vat_summary.text() == t("shell.assurance.vat.failed")
    assert screen._vat_table.isHidden()


def _project(tables: tuple[str, ...]) -> duckdb.DuckDBPyConnection:
    """مشروع فيه جداول بأسمائها الحقيقية: فترة، صافي، ضريبة."""
    connection = duckdb.connect()
    for name in tables:
        connection.execute(f'CREATE TABLE "{name}" ("period" VARCHAR, "net" DOUBLE, "vat" DOUBLE)')
        for period in ("2026-01", "2026-02"):
            connection.execute(f'INSERT INTO "{name}" VALUES (?, ?, ?)', (period, 1000.0, 140.0))  # noqa: S608 - الاسم من الاختبار
    return connection


def test_opening_a_project_fills_the_three_sources_by_name() -> None:
    """المشروع بيتفتح: الكارت بيقول اختار إيه بالاسم، والزرار شغال."""
    connection = _project(("ledger_2026", "vat_return_2026", "sales_invoices"))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger_2026")

    assert screen._vat_run.isEnabled()
    line = screen._vat_choice.text()
    assert "ledger_2026" in line
    assert "vat_return_2026" in line
    assert "sales_invoices" in line
    assert screen.run_vat_three_way() is not None
    assert not screen._vat_table.isHidden()


def test_a_missing_source_keeps_the_button_shut_and_names_it() -> None:
    """مفيش جدول إقرار: الزرار مقفول، والحصيلة بتقول «ناقص الإقرار» بالاسم."""
    connection = _project(("ledger_2026", "sales_invoices"))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger_2026")

    assert not screen._vat_run.isEnabled()
    # الرسالة بنصها، مش «الإقرار» جوه نص عام: أول نسخة من الاختبار ده كانت
    # بتعدّي على نص البداية اللي فيه كلمة «الإقرار» برضه.
    assert screen._vat_summary.text() == t(
        "shell.assurance.vat.incomplete", roles=t("shell.assurance.vat.columns.filed")
    )
    assert screen.run_vat_three_way() is None
    assert screen._vat_table.isHidden()


def test_taking_a_source_away_clears_the_old_result() -> None:
    """بعد مطابقة ناجحة، اختيار «—» لمصدر بيمسح النتيجة ويقفل الزرار."""
    connection = _project(("ledger_2026", "vat_return_2026", "sales_invoices"))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger_2026")
    assert screen.run_vat_three_way() is not None

    screen._vat_choices["return"].combo.setCurrentIndex(0)

    assert not screen._vat_run.isEnabled()
    assert screen._vat_table.isHidden()
    assert screen.run_vat_three_way() is None


def test_the_hand_can_change_what_detection_picked() -> None:
    """جدولين ينفعوا فواتير: الاكتشاف بيرفض، والقائمة اليدوية بتحسم."""
    connection = _project(("ledger_2026", "vat_return_2026", "sales_invoices", "purchase_invoices"))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "ledger_2026")
    assert not screen._vat_run.isEnabled()

    combo = screen._vat_choices["invoices"].combo
    combo.setCurrentIndex(combo.findText("sales_invoices · vat"))

    assert screen._vat_run.isEnabled()
    assert screen.run_vat_three_way() is not None


def test_a_date_period_column_is_grouped_by_month() -> None:
    """عمود تاريخ: بيتجمّع على الشهر — مطابقة يوم بيوم مش مطابقة ض.ق.م."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "sales_invoices" ("invoice_date" DATE, "vat" DOUBLE)')
    for day, amount in (("2026-01-04", 140.0), ("2026-01-19", 140.0), ("2026-02-05", 140.0)):
        connection.execute('INSERT INTO "sales_invoices" VALUES (?, ?)', (day, amount))
    screen = AssuranceScreen("light")
    screen.set_source(connection, "sales_invoices")

    docs = screen.vat_docs(VatSource("sales_invoices", "invoice_date", "vat", period_is_date=True))

    assert [doc.period for doc in docs] == ["2026-01", "2026-02"]
    assert docs[0].vat == Decimal("280")
    assert docs[1].vat == Decimal("140")
