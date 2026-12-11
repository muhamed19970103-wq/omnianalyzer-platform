"""سطر المرجع في شاشة الضمان بيميّز دور المحرك من اسم العمود اللي القارئ كتبه.

العيب اللي الاختبار ده بيحرسه: الشاشة كانت بتشيل أي اسم عمود مكتوب بحروف
لاتينية، فعمود القارئ اللي اسمه «Amount» كان يختفي من «المرجع» زي المفتاح
الداخلي «amount» بالظبط — معلومة حقيقية بتضيع.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from omni.assurance.engine import Finding, Reference, Severity
from omni.ui.shell.assurance_screen import _in_readers_words


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def _shown(column: str, aliases: dict[str, str]) -> str:
    finding = Finding(
        rule_id="R-1",
        severity=Severity.NOTE,
        title_ar="ملاحظة",
        detail_ar="",
        reference=Reference(row=1, column=column),
    )
    return _in_readers_words(finding, aliases).reference.column


def test_a_role_is_replaced_by_the_column_the_reader_named() -> None:
    assert _shown("amount", {"amount": "المبلغ"}) == "المبلغ"


def test_a_role_with_no_name_of_its_own_is_left_out() -> None:
    assert _shown("posting_date", {}) == ""


def test_a_column_name_the_reader_wrote_in_english_is_kept() -> None:
    assert _shown("Amount", {"amount": "المبلغ"}) == "Amount"


def test_a_column_name_the_reader_wrote_in_arabic_is_kept() -> None:
    assert _shown("تاريخ القيد", {}) == "تاريخ القيد"


def test_a_name_that_only_looks_like_a_role_is_kept() -> None:
    assert _shown("amount_total", {"amount": "المبلغ"}) == "amount_total"
