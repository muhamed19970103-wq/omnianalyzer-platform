"""شاشة الفحص والضمان: نتائج المحرك على الجدول المفتوح، لا على نسخة ثابتة.

الاختبار بيمشي من النافذة الكاملة: جدول فيه قيد غير متوازن، تحميل، ثم التاب.
وبيثبت إن الشاشة السليمة ما بتعرضش حاجة، وإن اللي بيتعرض جاي من المحرك.
"""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.assurance.engine import MAX_FINDINGS_PER_RULE, Finding, Severity, View, run_assurance
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.assurance_screen import AssuranceScreen


def _model(frame: pd.DataFrame) -> DuckTableModel:
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """نافذة كاملة على جدول فيه قيد غير متوازن."""
    frame = pd.DataFrame(
        {
            "القيد": ["J1", "J1", "J2"],
            "المدين": [100.0, 0.0, 50.0],
            "الدائن": [0.0, 90.0, 50.0],
        }
    )
    win = main_window(_model(frame), dataset_label="قيود", with_shell=True)
    yield win
    win.close()


def test_the_assurance_tab_is_its_own_screen(window) -> None:
    shell = window.shell

    assert isinstance(shell.assurance, AssuranceScreen)
    assert shell.assurance is not shell.dashboard
    assert shell.assurance is not shell.review_screen
    assert shell.assurance in [window.tabs.widget(index) for index in range(window.tabs.count())]


def test_an_unbalanced_entry_reaches_the_screen_from_the_engine(window) -> None:
    shell = window.shell
    shell._after_load({"dataset": "قيود", "rows": 3})
    shell.assurance.run_scan()

    findings = shell.assurance.findings()
    assert findings, "الجدول فيه قيد غير متوازن والشاشة فاضية"
    assert any(item.rule_id == "UNBALANCED_ENTRY" for item in findings)
    assert "خطأ" in shell.assurance.summary()


def test_the_screen_shows_what_the_engine_returns_not_its_own_copy(window) -> None:
    shell = window.shell
    shell._after_load({"dataset": "قيود", "rows": 3})
    shell.assurance.run_scan()

    connection = window.shell._grid_model().connection
    # نفس المدخل، بس مبني هنا باليد: عرض لاتيني مستقل عن كود الشاشة.
    connection.execute(
        'CREATE OR REPLACE TEMP VIEW probe AS SELECT "القيد" AS entry, '
        '"المدين" AS debit, "الدائن" AS credit FROM "src"'
    )
    expected = run_assurance(
        connection,
        View(name="probe", entry_column="entry", debit_column="debit", credit_column="credit"),
    )
    shown = shell.assurance.findings()
    assert [(item.rule_id, item.severity) for item in shown] == [
        (item.rule_id, item.severity) for item in expected
    ]


def test_a_clean_table_shows_no_finding(window) -> None:
    shell = window.shell
    clean = pd.DataFrame({"القيد": ["J1", "J2"], "المدين": [100.0, 50.0], "الدائن": [100.0, 50.0]})
    shell.assurance.set_source(_model(clean).connection, "src")
    shell.assurance.run_scan()

    assert shell.assurance.findings() == []
    assert "مفيش ملاحظات" in shell.assurance.summary(), shell.assurance.summary()


def test_a_table_with_no_known_role_is_not_reported_as_clean(window) -> None:
    """جدول مافيهوش ولا عمود يعرفه المحرك: الشاشة ما تقولش «مفيش ملاحظات».

    الشاشة كانت بتشغّل القواعد على صفر أدوار وتقول «الفحص تم، مفيش ملاحظات
    (قرأ 0 أدوار)» — ومحاسب أو مأمور ضريبة بيقراها «الملف سليم».
    """
    shell = window.shell
    foreign = pd.DataFrame({"كود الصنف": ["X1", "X2"], "الكمية": [3.0, 4.0]})
    shell.assurance.set_source(_model(foreign).connection, "src")
    shell.assurance.run_scan()

    summary = shell.assurance.summary()
    assert "مفيش ملاحظات" not in summary, summary
    assert "ماقراش ولا عمود" in summary, summary
    assert shell.assurance.findings() == []


def test_a_rule_that_hit_its_cap_is_not_reported_as_the_total(window) -> None:
    """قاعدة وقفت عند ٢٠٠: الشاشة بتقول «على الأقل» مش «٢٠٠ نتيجة».

    المحرك بيحدد كل قاعدة بـ`MAX_FINDINGS_PER_RULE` عشان جدول بايظ ما يغرقش
    الشاشة، والشاشة كانت بتطبع الرقم كإنه الإجمالي. الشاشة بتتغذّى هنا بنتيجة
    القاعدة بالحرف (٢٠٠ ملاحظة لقاعدة واحدة)، لأن ده اللي بيوصلها.
    """
    screen = window.shell.assurance
    screen.set_source(
        _model(pd.DataFrame({"القيد": ["J1"], "المدين": [1.0], "الدائن": [1.0]})).connection, "src"
    )
    screen.run_scan()

    screen._findings = [
        Finding(
            rule_id="duplicate_entries", severity=Severity.WARNING, title_ar="تكرار", detail_ar="صف"
        )
        for _ in range(MAX_FINDINGS_PER_RULE)
    ]
    screen._ran = True
    screen._fill()

    summary = screen.summary()
    # الجمع الصح: «200 نتيجة»، «قاعدة واحدة وقفت»، «200 تحذير» — مش «200 نتيجة على
    # الأقل · 1 قاعدة وقفت · 200 تحذير».
    assert "قاعدة واحدة وقفت عند أول" in summary, summary
    assert "200 نتيجة" in summary, summary
    assert "200 تحذير" in summary, summary
    assert "1 قاعدة" not in summary, summary
