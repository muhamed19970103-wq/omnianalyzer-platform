"""الفحص بيكتب أسماء أعمدة القارئ، ولو ما قدرش يشتغل بيقول كده.

العيب اللي الاختبار ده بيحرسه: المحرك بيسمّي الدور الداخلي («amount») فيظهر
للمستخدم بدل «المبلغ» اللي هو سمّاه، ولما الفحص يفشل الشاشة كانت بتفضل «لم
يُشغَّل فحص بعد» من غير أي رسالة — زرار بيدوس ومايحصلش حاجة.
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


def test_a_finding_names_the_column_the_reader_named(app) -> None:
    """اسم الدور الداخلي بيتحوّل لاسم العمود اللي القارئ شايفه."""
    finding = Finding(
        rule_id="R-1",
        severity=Severity.WARNING,
        title_ar="مبلغ مكرر",
        detail_ar="العمود «amount» فيه 2 صف بنفس المبلغ.",
        reference=Reference(),
    )
    shown = _in_readers_words(finding, {"amount": "المبلغ"})
    assert "«المبلغ»" in shown.detail_ar
    assert "«amount»" not in shown.detail_ar
    # and a finding that never mentions a role is left exactly as it was
    untouched = _in_readers_words(finding, {})
    assert untouched.detail_ar == finding.detail_ar
