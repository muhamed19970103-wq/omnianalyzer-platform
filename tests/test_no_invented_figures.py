"""شاشة ما بتعرضش رقم من عندها: الرقم بيجي من الجدول، أو بتظهر «—».

العيب اللي الاختبار ده بيحرسه: شاشة «اللوحات» كانت بتعرض أربع كروت بأرقام
مكتوبة في الكود (صافي ربح 11,479,303.75، فجوة مطابقة 12,450.00)، وداتا الرسوم
التلاتة، وخمس ملاحظات، وعدّاد صفوف في شريط الحالة — كلها من غير ما تسأل الداتا.
موديل بيرفض كل استعلام عبّى الكروت بنفس الأرقام بالحرف.

المحاسب بيقرا الرقم اللي على الشاشة على إنه دفتره، فالرقم المزيف أسوأ من «—»
ومن شاشة فاضية. الاختبار ده بيفتح الشاشات بموديل بيرفض الاستعلامات ويتأكد إن
مفيش كارت بيعرض رقم، وإن أعمدة الرسم بتجمع لنفس الرقم اللي الكارت بيقوله.
"""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from omni import __version__
from omni.branding.catalog import t
from omni.ui.grid import DuckTableModel
from omni.ui.shell.dashboard import MAX_BARS, DashboardScreen
from omni.ui.views.dashboards import STATE_EMPTY, DashboardsScreen

#: The one mark a screen uses when it has no number to show.
DASH = "—"


class RefusingModel(DuckTableModel):
    """جدول كل استعلام فيه بيرمي: الحالة اللي اتصال واقع بيسبها."""

    def query(self, sql: str, params: object = None) -> list[tuple[object, ...]]:
        """Refuse every query, the way a lost connection does."""
        raise RuntimeError(f"query refused: {sql} {params}")


def _connection(frame: pd.DataFrame) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.register("src", frame)
    return connection


def _model(frame: pd.DataFrame) -> DuckTableModel:
    """A table that answers normally."""
    return DuckTableModel(_connection(frame), "src")


def _refusing(frame: pd.DataFrame) -> DuckTableModel:
    """The same table, with every query failing."""
    return RefusingModel(_connection(frame), "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def test_the_design_screen_invents_no_figure(app) -> None:
    """الشاشة التصميمية: أربع كروت «—»، جدول تنبيهات فاضي، ومفيش رقم في أي نص."""
    screen = DashboardsScreen(None, "light", None)
    screen.resize(1200, 800)
    screen.show()
    app.processEvents()
    try:
        assert [card.value.text() for card in screen.kpis] == [DASH] * 4
        assert screen.alerts.rowCount() == 0
        assert screen.state() == STATE_EMPTY
        # The build's own version is the only true figure the screen carries.
        figures = [
            label.text()
            for label in screen.findChildren(QLabel)
            if any(character.isdigit() for character in label.text())
        ]
        assert figures == [f"RTL · WCAG AA · الإصدار {__version__}"], figures
    finally:
        screen.close()


def test_the_dashboard_shows_dashes_when_its_query_fails(app) -> None:
    """استعلام بيرمي بيسيب «—» مش آخر أرقام كانت على الشاشة."""
    frame = pd.DataFrame({"الحساب": ["A", "B"], "المبلغ": [10.0, 20.0]})
    screen = DashboardScreen(_refusing(frame), "light")
    screen.resize(1200, 700)
    screen.show()
    app.processEvents()
    try:
        assert [card.value.text() for card in screen.cards] == [DASH] * 3
        assert screen.empty.text() == t("shell.dashboard.query_failed")
        assert screen.chart.series() == []
    finally:
        screen.close()


def test_the_bars_add_up_to_the_total_card(app) -> None:
    """الأعمدة بتطوي الباقي في «أخرى»، فمجموعها = كارت الإجمالي على نفس الشاشة."""
    frame = pd.DataFrame(
        {
            "الحساب": [f"A{index:02d}" for index in range(20)],
            "المبلغ": [float(index + 1) for index in range(20)],
        }
    )
    screen = DashboardScreen(_model(frame), "light")
    screen.resize(1200, 700)
    screen.show()
    app.processEvents()
    try:
        bars = screen.series()
        assert len(bars) == MAX_BARS + 1
        assert bars[-1][0] == t("shell.dashboard.other")
        total = screen.totals()["total"]
        assert sum(value for _label, value in bars) == pytest.approx(total)
        card = float(screen.cards[0].value.text().replace(",", ""))
        assert card == pytest.approx(total)
        assert sum(value for _label, value in bars) == pytest.approx(card)

        # العدّ كمان تجميع بيتجمع: مجموع أعمدة العدّ = كارت الإجمالي.
        screen.aggregation_box.setCurrentText(t("shell.dashboard.count"))
        app.processEvents()
        counted = screen.series()
        assert sum(value for _label, value in counted) == pytest.approx(
            screen.totals()["total"]
        )
    finally:
        screen.close()


def test_a_table_with_exactly_the_bar_count_gets_no_other_bar(app) -> None:
    """جدول عدد مجموعاته = عدد الأعمدة ما بياخدش عمود «أخرى» فاضي."""
    frame = pd.DataFrame(
        {
            "الحساب": [f"A{index:02d}" for index in range(MAX_BARS)],
            "المبلغ": [1.0 for _index in range(MAX_BARS)],
        }
    )
    screen = DashboardScreen(_model(frame), "light")
    try:
        bars = screen.series()
        assert len(bars) == MAX_BARS
        assert all(label != t("shell.dashboard.other") for label, _value in bars)
    finally:
        screen.close()
