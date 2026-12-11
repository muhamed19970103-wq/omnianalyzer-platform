"""السجل المترابط على الشاشة: صف واحد لكل كيان، ومصدر كل قيمة جنبه.

بيتقاس من النافذة الكاملة: تلات مصادر (إكسل وPDF ودفتر قاعدة بيانات) لنفس الشركة،
والجدول لازم يعرض صف واحد فيه المصادر التلاتة، والاختلاف يتعلّم، والمقارنة القديمة
تفضل شغالة من مفتاح التبديل.
"""

from __future__ import annotations

import os

import duckdb
import pytest
from PySide6.QtWidgets import QApplication

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell import cross_source_screen as screen_module
from omni.ui.shell.cross_source_screen import CrossSourceScreen

NILE = "شركة النيل للتجارة"
NILE_TAX = "310123456700003"
DELTA = "شركة الدلتا للشحن"
DELTA_TAX = "310999888777666"


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def _detail_text(screen: CrossSourceScreen) -> str:
    """لوحة التفاصيل كلها كنص واحد: العنوان وكل خلية في كل سطر."""
    cells = [str(cell) for row in screen._linked_detail.rows for cell in row]
    return " ".join([screen._linked_detail_head.text(), *cells])


def _connection(*, pdf_name: str = NILE, db_name: str = NILE) -> duckdb.DuckDBPyConnection:
    """تلات عروض لنفس الشركة، وشركة تانية ظهرت في الإكسل بس."""
    opened = duckdb.connect()
    opened.execute("CREATE TABLE sales (name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2))")
    opened.execute("INSERT INTO sales VALUES (?, ?, ?)", [NILE, NILE_TAX, 410.40])
    opened.execute("INSERT INTO sales VALUES (?, ?, ?)", [DELTA, DELTA_TAX, 75.00])
    opened.execute(
        "CREATE TABLE invoice (name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2), page INTEGER)"
    )
    opened.execute("INSERT INTO invoice VALUES (?, ?, ?, ?)", [pdf_name, NILE_TAX, 410.40, 3])
    opened.execute("CREATE TABLE ledger (name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2))")
    opened.execute("INSERT INTO ledger VALUES (?, ?, ?)", [db_name, NILE_TAX, 410.40])
    return opened


@pytest.fixture
def window():
    """نافذة كاملة على اتصال فيه التلات مصادر."""
    connection = _connection()
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="مبيعات", with_shell=True)
    yield win
    win.close()


def _open(window) -> CrossSourceScreen:
    """افتح الشاشة من الشريط زي محمد."""
    window.shell.ribbon.button("cross_source").click()
    return window.shell.cross_source


def _pick(screen: CrossSourceScreen, names: tuple[str, ...]) -> CrossSourceScreen:
    """اختار المصادر التلاتة وأعمدة المبلغ زي ما محمد بيعمل بالإيد."""
    while len(screen._linked_rows) < len(names):
        screen._add_linked_source()
    for (_box, view, amount, _key), name in zip(screen._linked_rows, names, strict=False):
        view.combo.setCurrentText(name)
        amount.combo.setCurrentText("amount")
    return screen


def test_the_linked_record_is_the_default_mode_and_the_old_compare_still_runs(window) -> None:
    """السجل المترابط هو الأساسي، ومقارنة المصدرين لسه شغالة من مفتاح التبديل."""
    screen = _open(window)
    assert screen.mode() == "linked"
    assert not screen._linked_table.isHidden()
    assert screen._table.isHidden()

    screen.set_mode("compare")
    assert screen._table.isVisibleTo(screen)
    _pick(screen, ("sales", "invoice"))
    screen._left.combo.setCurrentText("sales")
    screen._right.combo.setCurrentText("invoice")
    screen._left_amount.combo.setCurrentText("amount")
    screen._right_amount.combo.setCurrentText("amount")
    comparison = screen.compare()
    assert comparison is not None, screen.last_error()
    assert comparison.rows, "the old compare path returned no rows"


def test_one_row_per_entity_although_three_sources_saw_it(window) -> None:
    """النيل في تلات مصادر: صف واحد، والدلتا صف تاني."""
    screen = _pick(_open(window), ("sales", "invoice", "ledger"))
    linked = screen.link()
    assert linked is not None, screen.last_error()
    assert linked.entities == 2
    assert len(linked.sources) == 3
    rows = screen._linked_table.rows
    assert len(rows) == 2
    nile = next(row for row in rows if any(NILE in str(cell) for cell in row))
    # الخلية بتقول القيمة الأولى وبعدها كلمة بالعربي بعدد الباقي — «1+» كانت
    # شكل علامة تقنية في جدول محاسب — والتفاصيل التلاتة في اللوحة تحت الجدول.
    assert any("قيمتين تانيتين" in str(cell) for cell in nile)
    detail = _detail_text(screen)
    assert all(source in detail for source in ("sales", "invoice", "ledger"))


def test_a_value_carries_the_page_it_was_read_from(window) -> None:
    """قيمة الاسم من الفاتورة بتقول الصفحة اللي اتقرأت منها."""
    screen = _pick(_open(window), ("sales", "invoice", "ledger"))
    screen.link()
    assert "invoice 3" in _detail_text(screen)


def test_a_conflicting_name_is_marked_and_both_values_stay() -> None:
    """اسم مختلف في الدفتر: الخلية معلّمة بـ≠ والقيمتين موجودين بمصدرهم."""
    connection = _connection(db_name="النيل للتجارة")
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="مبيعات", with_shell=True)
    try:
        screen = _pick(_open(win), ("sales", "invoice", "ledger"))
        linked = screen.link()
        assert linked is not None, screen.last_error()
        nile = next(row for row in linked.rows if len(row.members) == 3)
        assert "name" in nile.conflicts
        rows = screen._linked_table.rows
        cell = next(str(item) for row in rows for item in row if NILE in str(item))
        assert cell.startswith(t("shell.cross_source.linked.conflict"))
        detail = _detail_text(screen)
        assert NILE in detail
        assert "النيل للتجارة" in detail
    finally:
        win.close()


def test_the_detail_panel_is_adjustable_and_every_row_is_reachable() -> None:
    """الجدول واللوحة بيتقاسموا المساحة، ومفيش صف مقصوص في آخر اللوحة.

    على 1366 اللوحة كانت بتاخد صف ونص، وآخر صف كان بيتقطع عند حد النافذة.
    """
    connection = _connection(db_name="النيل للتجارة")
    win = main_window(DuckTableModel(connection, "sales"), dataset_label="مبيعات", with_shell=True)
    try:
        win.resize(1366, 768)
        win.show()
        screen = _pick(_open(win), ("sales", "invoice", "ledger"))
        assert screen.link() is not None, screen.last_error()
        for _ in range(5):
            QApplication.processEvents()
        detail = screen._linked_detail
        card = screen._card
        assert detail.rowCount() == 9
        # مفيش صف مقصوص عند حد اللوحة: آخر صف ظاهر بيبان كامل.
        viewport = detail.viewport().height()
        last_visible = detail.rowAt(viewport - 1)
        assert last_visible >= 1
        assert detail.visualItemRect(detail.item(last_visible, 0)).bottom() <= viewport
        inside = detail.mapTo(card, detail.rect().bottomLeft()).y() <= card.rect().bottom()
        assert inside, "لوحة التفاصيل طالعة بره الكارت، يعني صفوفها الأخيرة مش ممكن توصلها"
        # سبليتر بيتظبط: للجدول وللوحة نصيب موجب.
        first, second = screen._linked_split.sizes()
        assert first > 0
        assert second > 0
        # كل الحقول بتوصلها: انزل لآخر اللوحة، آخر صف لازم يبان كامل.
        bar = detail.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        QApplication.processEvents()
        last = detail.visualItemRect(detail.item(detail.rowCount() - 1, 0))
        assert last.bottom() <= detail.viewport().height()
        # مكان القراءة بقى بالعربي زي باقي الشاشة: «صف 2» مش `row 1`.
        assert detail.rows[-1] == ["المبلغ", "410.40", "sales", "صف 2"]
    finally:
        win.close()


def test_a_failed_link_says_so_instead_of_an_empty_table(window, monkeypatch) -> None:
    """فشل التجميع ما يتقراش «مفيش كيانات»: الشاشة بتقول فشل وسببها."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("ledger is locked")

    monkeypatch.setattr(screen_module, "link_sources", refuse)
    screen = _pick(_open(window), ("sales", "invoice"))
    assert screen.link() is None
    assert screen.last_error() is not None
    assert "ledger is locked" in screen._linked_summary.text()
    assert screen._linked_table.rows == []
