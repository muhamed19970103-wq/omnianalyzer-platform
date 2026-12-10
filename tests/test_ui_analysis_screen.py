"""شاشة التحليل موصولة، وبتعرض تحليل حقيقي مش نسخة من اللوحة.

الاختبار بيمشي من المسار اللي المستخدم بيمشي فيه: نافذة كاملة بالشِل، ثم التنقّل
للتاب، ثم قراءة اللي ظاهر. مش بينادي الشاشة على جنب، لأن العيب اللي كان موجود
(الـ"analysis" بيشاور على `self.dashboard`) كان بيمسك لو الاختبار بيسأل الشاشة
مباشرة بدل ما يدوس على اللي المستخدم بيدوس عليه.
"""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.analysis import AnalysisScreen

#: قيمة واحدة شاذة عن الباقي، لحدود Tukey.
OUTLIER = 900.0


def model() -> DuckTableModel:
    """جدول صغير فيه عمود نصي وعمود رقمي وقيمة شاذة."""
    frame = pd.DataFrame(
        {
            "city": ["القاهرة", "الجيزة", "القاهرة", "أسوان", "القاهرة"],
            "total": [10.0, 12.0, 11.0, OUTLIER, 10.5],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """نافذة كاملة بالشِل."""
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    yield win
    win.close()


def test_the_analysis_tab_is_its_own_screen_not_the_dashboard(window) -> None:
    shell = window.shell

    assert isinstance(shell.analysis, AnalysisScreen)
    assert shell.analysis is not shell.dashboard, "التحليل لسه بيشاور على اللوحة"


def test_the_analysis_tab_has_its_own_tab_and_the_nav_opens_it(window) -> None:
    shell = window.shell
    titles = [window.tabs.tabText(index) for index in range(window.tabs.count())]

    assert titles.count(titles[-1]) == 1
    assert shell.analysis in [window.tabs.widget(index) for index in range(window.tabs.count())], (
        "شاشة التحليل مش تاب في النافذة"
    )
    shell.show_tab(shell.analysis)
    assert window.tabs.currentWidget() is shell.analysis


def test_the_screen_reads_the_open_table_through_its_own_connection(window) -> None:
    shell = window.shell
    shell._after_load({"dataset": "مجموعة تجريبية", "rows": 5})

    rows = shell.analysis.rows()
    assert [row[0] for row in rows] == ["city", "total"], "الأعمدة مش أعمدة الجدول"
    assert "5" in shell.analysis.summary()
    assert "القاهرة" in shell.analysis.ranking()


def test_the_outlier_in_the_table_is_named_on_the_screen(window) -> None:
    shell = window.shell
    shell._after_load({"dataset": "مجموعة تجريبية", "rows": 5})

    anomalies = shell.analysis.anomalies()
    assert anomalies, "القيمة الشاذة ما اتلقطتش"
    assert any(str(int(OUTLIER)) in item for item in anomalies), anomalies


def test_a_different_table_changes_every_line(window) -> None:
    shell = window.shell
    shell._after_load({"dataset": "مجموعة تجريبية", "rows": 5})
    before = (shell.analysis.summary(), shell.analysis.ranking(), shell.analysis.rows())

    frame = pd.DataFrame({"dept": ["أ", "ب"], "amount": [5.0, 7.0]})
    connection = duckdb.connect()
    connection.register("other", frame)
    shell.analysis.set_source(connection, "other")
    after = (shell.analysis.summary(), shell.analysis.ranking(), shell.analysis.rows())

    assert after != before, "الشاشة بتعرض نفس الحاجة بعد تغيير الجدول"
    assert [row[0] for row in shell.analysis.rows()] == ["dept", "amount"]
