"""الطرق اللي الشاشتين بتقرا بيها حالتها: مفيش واحدة فيهم بتتنادى من غير تست.

العيب اللي الاختبار ده بيحرسه: `has_run` و`roles_read` و`draw_sample` و
`detect_vat_sources` و`show_saved` و`items` و`ReviewDecision.line` كانوا مكتوبين
ومفيش تست بينادي عليهم — أي كسر فيهم ماكانش هيبان.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication

from omni.ui.app import create_app
from omni.ui.components import design
from omni.ui.shell.assurance_screen import AssuranceScreen
from omni.ui.shell.review_screen import ReviewDecision, ReviewItem, ReviewScreen

LEDGER = (
    ("JV-1", "2026-01-04", "الصندوق", 5000.0),
    ("JV-2", "2026-01-05", "البنك", -51981.0),
    ("JV-3", "2026-01-06", "الموردون", 7000.0),
    ("JV-4", "2026-01-07", "المصروفات", 9000.0),
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return create_app([])


def _connection() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute(
        'CREATE TABLE "قيود" ("رقم القيد" VARCHAR, "تاريخ القيد" VARCHAR, '
        '"الحساب" VARCHAR, "المبلغ" DOUBLE)'
    )
    for row in LEDGER:
        connection.execute('INSERT INTO "قيود" VALUES (?, ?, ?, ?)', row)
    for name in ("ledger", "filed", "invoices"):
        connection.execute(f'CREATE TABLE "{name}" ("period" VARCHAR, "net" DOUBLE, "vat" DOUBLE)')
        connection.execute(
            f'INSERT INTO "{name}" VALUES (?, ?, ?)',  # noqa: S608
            ("2026-01", 1000.0, 140.0),
        )
    return connection


def test_the_screen_says_whether_it_has_run() -> None:
    screen = AssuranceScreen()
    assert screen.has_run() is False
    screen.set_source(_connection(), "قيود")
    assert screen.has_run() is False, "الفحص اتقال إنه اشتغل قبل ما يتشغّل"
    screen.run_scan()
    assert screen.has_run() is True


def test_the_screen_says_how_many_columns_it_read() -> None:
    screen = AssuranceScreen()
    screen.set_source(_connection(), "قيود")
    assert screen.roles_read() == 0
    screen.run_scan()
    assert screen.roles_read() > 0, "الشاشة معرفتش أي عمود في جدول فيه أعمدة معروفة"


def test_a_sample_is_drawn_with_its_seed_on_the_screen() -> None:
    screen = AssuranceScreen()
    assert screen.draw_sample() == 0, "عينة من غير جدول مفتوح"
    screen.set_source(_connection(), "قيود")
    drawn = screen.draw_sample()
    assert drawn == len(LEDGER)
    summary = screen.sample_summary()
    assert str(AssuranceScreen.SAMPLE_SEED) in summary, summary
    assert screen.sample_indexes()


def test_vat_sources_are_detected_from_the_project_tables() -> None:
    screen = AssuranceScreen()
    assert screen.detect_vat_sources() is None, "اكتشاف من غير جدول مفتوح"
    screen.set_source(_connection(), "قيود")
    proposal = screen.detect_vat_sources()
    assert proposal is not None, "التلات جداول موجودة والاكتشاف رجع فاضي"


def test_the_review_screen_shows_its_items() -> None:
    screen = ReviewScreen()
    assert screen.items() == []
    item = ReviewItem(row=1, column="المبلغ", code="missing", why="قيمة ناقصة")
    screen._items = [item]
    assert screen.items() == [item]


def test_saved_decisions_are_shown_without_a_row_behind_them() -> None:
    screen = ReviewScreen()
    lines = ["قبول — صف 2 — المبلغ: الخلية فاضية", "رفض — صف 3 — التاريخ: مش واضح"]
    assert screen.show_saved(lines) == 2
    assert screen.saved_lines() == lines


def test_a_decision_line_names_the_verdict_the_row_and_the_reason() -> None:
    decision = ReviewDecision(
        row=4, column="المبلغ", reason="مراجعة يدوية", accepted=True, decided_at="2026-01-01T10:00"
    )
    line = decision.line()
    assert "5" in line, line
    assert "المبلغ" in line
    assert "مراجعة يدوية" in line


def test_no_cell_on_the_assurance_screen_paints_wider_than_its_column() -> None:
    """كل خانة في الشاشة: اللي بيترسم فعلًا بيدخل في عرضها."""
    screen = AssuranceScreen()
    screen.set_source(_connection(), "قيود")
    screen.run_scan()
    screen.show()
    QApplication.instance().processEvents()
    table = screen._table
    delegate = table.delegate
    padding = design.metric("table_cell_padding_x")
    metrics = QFontMetricsF(table.view.font())
    checked = 0
    for row in range(table.model.rowCount()):
        for column in range(table.model.columnCount()):
            width = table.view.horizontalHeader().sectionSize(column) - 2 * padding
            painted = delegate.shown_text(table.model.index(row, column), float(width))
            if not painted:
                continue
            checked += 1
            assert metrics.horizontalAdvance(painted) <= width + 1, (row, column, painted)
    assert checked > 0, "مافيش خانات اتفحصت"
