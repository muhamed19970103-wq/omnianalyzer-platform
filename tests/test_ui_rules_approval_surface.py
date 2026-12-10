"""سطح نتائج القواعد: كل نتيجة بتتعرض، وغير المعتمد بيبان بكلمة المحرك نفسها."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from typing import Any

from omni.rules.approval import NOT_APPROVED_AR, ApprovalState
from omni.rules.engine import PackEvaluation, RuleOutcome
from omni.rules.models import RuleSeverity
from omni.ui.rules_panel import RulesPanel


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    from omni.ui.app import create_app  # noqa: PLC0415

    return create_app([])


def _outcome(rule_id: str, status: str, *, approved: bool, message: str = "") -> RuleOutcome:
    return RuleOutcome(
        rule_id=rule_id,
        status=status,  # type: ignore[arg-type]
        severity=RuleSeverity.HIGH,
        message_ar=message,
        approval=ApprovalState.REVIEWED if approved else ApprovalState.UNREVIEWED,
        rule_version="1.0",
        reviewed_by="م. سامي" if approved else None,
    )


def _evaluation(*outcomes: RuleOutcome) -> PackEvaluation:
    return PackEvaluation(
        pack_id="EG-VAT",
        version="1.0",
        content_hash="0" * 64,
        on_date=date(2026, 12, 10),
        outcomes=tuple(outcomes),
    )


@pytest.mark.usefixtures("app")
def test_every_outcome_is_on_screen_including_the_ones_that_passed() -> None:
    panel = RulesPanel()
    evaluation = _evaluation(
        _outcome("EG-VAT-001", "passed", approved=True),
        _outcome("EG-VAT-002", "violated", approved=True, message="الفرق أكبر من الحد"),
        _outcome("EG-VAT-003", "error", approved=True),
    )
    assert panel.show_evaluation(evaluation) == 3
    texts = panel.row_texts()
    assert len(texts) == 3
    assert any("عدّت" in text for text in texts)
    assert any("مخالفة" in text for text in texts)
    assert any("تعذّر التقييم" in text for text in texts)


@pytest.mark.usefixtures("app")
def test_an_unreviewed_rule_carries_the_engines_own_words_on_its_row() -> None:
    panel = RulesPanel()
    panel.show_evaluation(
        _evaluation(
            _outcome("EG-VAT-004", "passed", approved=False),
            _outcome("EG-VAT-005", "violated", approved=True, message="فرق"),
        )
    )
    unreviewed = panel.row_texts()[0]
    assert NOT_APPROVED_AR in unreviewed
    assert NOT_APPROVED_AR not in panel.row_texts()[1]


@pytest.mark.usefixtures("app")
def test_a_pack_with_an_unreviewed_rule_shows_the_banner() -> None:
    panel = RulesPanel()
    panel.show_evaluation(_evaluation(_outcome("EG-VAT-006", "passed", approved=False)))
    assert panel.is_banner_visible()
    assert panel.banner_text() == NOT_APPROVED_AR


@pytest.mark.usefixtures("app")
def test_a_fully_reviewed_pack_shows_nothing_at_all() -> None:
    panel = RulesPanel()
    panel.show_evaluation(_evaluation(_outcome("EG-VAT-007", "passed", approved=True)))
    assert not panel.is_banner_visible()
    assert panel.banner_text() == ""
    assert NOT_APPROVED_AR not in " ".join(panel.row_texts())


@pytest.mark.usefixtures("app")
def test_a_fiscal_pack_gets_a_banner_and_no_per_rule_rows() -> None:
    """حزم fiscal بترجّع أرقام مش نتايج، فالوسم على الحزمة بس."""

    class _Pack:
        is_approved = False
        approval_flag = NOT_APPROVED_AR

    panel = RulesPanel()
    assert panel.show_pack(_Pack()) == 0
    assert panel.banner_text() == NOT_APPROVED_AR
    assert panel.row_texts() == []

    class _Approved(_Pack):
        is_approved = True
        approval_flag = ""

    panel.show_pack(_Approved())
    assert not panel.is_banner_visible()


def _window_with_shell() -> Any:
    """نافذة كاملة بقشرة، عشان السطح يتجرّب من مكانه الحقيقي مش من الكلاس لوحده."""
    import duckdb  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    from omni.ui.app import main_window  # noqa: PLC0415
    from omni.ui.grid import DuckTableModel  # noqa: PLC0415

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame({"المبلغ": [100.0, 100.0]}))
    return main_window(DuckTableModel(connection, "src"), dataset_label="قيود", with_shell=True)


@pytest.mark.usefixtures("app")
def test_the_panel_is_mounted_in_the_assurance_screen_and_reachable_from_the_window() -> None:
    """اللوحة متنصّبة في شاشة «الفحص والضمان» اللي في شريط التابات."""
    window = _window_with_shell()
    try:
        screen = window.shell.assurance
        assert screen in [window.tabs.widget(index) for index in range(window.tabs.count())], (
            "شاشة الضمان مش في شريط التابات"
        )
        panels = screen.findChildren(RulesPanel)
        assert panels, "لوحة نتايج القواعد مش متنصّبة في الشاشة"
        assert panels[0] is screen.rules
    finally:
        window.close()


@pytest.mark.usefixtures("app")
def test_the_screen_shows_every_result_with_the_engines_own_flag() -> None:
    """الشاشة بتمرّر التقييم للوحة، والوسم هو كلمة المحرك بالحرف."""
    window = _window_with_shell()
    try:
        screen = window.shell.assurance
        shown = screen.show_rules(
            _evaluation(
                _outcome("EG-VAT-010", "violated", approved=False, message="فرق ١٢ جنيه"),
                _outcome("EG-VAT-011", "passed", approved=True),
            )
        )
        assert shown == 2
        assert not screen.rules_host.isHidden(), "اللوحة فضلت مخفية بعد ما اتعرض تقييم"
        texts = screen.rules.row_texts()
        assert len(texts) == 2
        assert NOT_APPROVED_AR in texts[0]
        assert NOT_APPROVED_AR not in texts[1]
        assert screen.rules.banner_text() == NOT_APPROVED_AR
    finally:
        window.close()


@pytest.mark.usefixtures("app")
def test_the_screen_starts_with_the_card_hidden() -> None:
    """قبل أي تقييم مفيش كارت فاضي بياخد نص الشاشة."""
    window = _window_with_shell()
    try:
        assert window.shell.assurance.rules_host.isHidden()
    finally:
        window.close()


@pytest.mark.usefixtures("app")
def test_a_long_pack_is_fully_drawn_and_the_screen_scrolls_to_its_last_row() -> None:
    """حزمة طويلة على شاشة قصيرة: السطور كلها بتترسم، والشاشة بتسكرول لآخرها.

    العيب اللي الاختبار ده بيحرسه: الكروت بقت تلاتة، والكارت التالت كان بيتضغط
    على قد الشاشة فسطوره بتتقصّ جواه من غير أي طريقة توصّلها.
    """
    from PySide6.QtWidgets import QApplication  # noqa: PLC0415

    from omni.ui.shell.assurance_screen import AssuranceScreen  # noqa: PLC0415

    screen = AssuranceScreen("light")
    screen.resize(900, 420)
    screen.show()
    try:
        outcomes = [
            _outcome(f"EG-VAT-{index:03d}", "violated", approved=False, message="فرق في القيد")
            for index in range(1, 13)
        ]
        screen.show_rules(_evaluation(*outcomes))
        QApplication.processEvents()

        panel = screen.rules
        assert len(panel.row_texts()) == 12
        # الطول المطلوب على العرض الحالي، مش `sizeHint` اللي بيفترض عرض تاني.
        assert panel.height() >= panel.minimumHeight(), "سطور القواعد اتعصّرت جوه اللوحة"

        bar = screen.rules_host.verticalScrollBar()
        viewport = screen.rules_host.viewport()
        assert bar.maximum() > 0, "الحزمة الطويلة ليها سطور مالهاش طريق توصله"
        # مدى السكرول بيغطي اللوحة كلها: آخر سطر ممكن يوصله القارئ.
        assert bar.maximum() >= panel.height() - viewport.height() - 1, "آخر سطر لسه مقصوص"
        bar.setValue(bar.maximum())
        QApplication.processEvents()
        bottom = panel.mapTo(viewport, panel.rect().bottomLeft()).y()
        assert bottom <= viewport.height() + 1, "قاع اللوحة لسه بعيد عن مدى السكرول"
    finally:
        screen.close()


def test_both_sheets_paint_the_flag_and_leave_the_host_flat() -> None:
    """الوسم لازم يبان: الورقتين بيلوّنوا البانر بلون الخطر، والحاوية شفافة."""
    theme = Path("src/omni/ui/assets/theme")
    for mode, colour in (("light", "#AC2B25"), ("dark", "#F26D6D")):
        sheet = (theme / f"omnianalyzer-b-{mode}.qss").read_text(encoding="utf-8")
        assert "QLabel#ruleApprovalBanner" in sheet, f"{mode}: البانر من غير ستايل"
        banner = sheet.split("QLabel#ruleApprovalBanner")[1].split("}")[0]
        assert colour in banner, f"{mode}: البانر مش بلون الخطر"
        assert "font-weight: bold" in banner, f"{mode}: الوسم مش بولد"
        assert "QScrollArea#rulesHost" in sheet, f"{mode}: الحاوية من غير ستايل"
