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
from omni.ui.shell.assurance_screen import AssuranceScreen, _in_readers_words


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def test_a_finding_names_the_column_the_reader_named() -> None:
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


def test_the_reference_names_the_column_the_reader_named() -> None:
    """سطر المرجع بيكتب اسم العمود اللي القارئ سمّاه، مش الدور الداخلي."""
    finding = Finding(
        rule_id="R-2",
        severity=Severity.ERROR,
        title_ar="مبلغ سالب",
        detail_ar="العمود «amount» فيه صف بمجموع -51981.00.",
        reference=Reference(row=3, column="amount", amount="-51981.00"),
    )
    shown = _in_readers_words(finding, {"amount": "المبلغ"})
    assert shown.reference.column == "المبلغ"
    assert "«المبلغ»" in shown.detail_ar


def test_the_reference_amount_is_written_like_every_other_number() -> None:
    """المبلغ في المرجع بيمشي على `number_text`: فاصلة آلاف وخانتين."""
    finding = Finding(
        rule_id="R-3",
        severity=Severity.WARNING,
        title_ar="مبلغ مدوّر",
        detail_ar="",
        reference=Reference(row=3, column="amount", amount="-51981.00"),
    )
    shown = _in_readers_words(finding, {"amount": "المبلغ"})
    # الإشارة السالبة بعلامة اتجاه قبلها (\u200e-) عشان تفضل على شمال الرقم في RTL.
    assert shown.reference.amount == "\u200e-51,981.00"


def test_a_role_with_no_name_of_its_own_is_left_out_of_the_reference() -> None:
    """دور مالوش اسم عند القارئ بيتشال، مش بيتطبع بالإنجليزي."""
    finding = Finding(
        rule_id="R-4",
        severity=Severity.WARNING,
        title_ar="تاريخ في المستقبل",
        detail_ar="",
        reference=Reference(row=3, column="posting_date"),
    )
    shown = _in_readers_words(finding, {"amount": "المبلغ"})
    assert shown.reference.column == ""
    assert "posting_date" not in shown.reference.column


def test_a_column_name_the_reader_wrote_is_kept_as_it_is() -> None:
    """الاسم اللي القارئ كتبه بنفسه (عربي) بيفضل زي ما هو."""
    finding = Finding(
        rule_id="R-5",
        severity=Severity.NOTE,
        title_ar="ملاحظة",
        detail_ar="",
        reference=Reference(row=1, column="تاريخ القيد"),
    )
    shown = _in_readers_words(finding, {"amount": "المبلغ"})
    assert shown.reference.column == "تاريخ القيد"


def _screen_with(findings: list[Finding]) -> AssuranceScreen:
    """شاشة مليانة نتايج من غير قاعدة بيانات: الجدول بيتكتب من النتايج نفسها."""
    screen = AssuranceScreen()
    screen._findings = [_in_readers_words(finding, {"amount": "المبلغ"}) for finding in findings]
    screen._ran = True
    screen._fill()
    return screen


def test_the_rule_column_names_the_rule_in_arabic() -> None:
    """عمود «القاعدة» بيكتب اسم القاعدة بالعربي، مش الكود الإنجليزي."""
    screen = _screen_with(
        [
            Finding(
                rule_id="SINGLE_SIDED_ENTRY",
                severity=Severity.ERROR,
                title_ar="قيد بطرف واحد",
                detail_ar="القيد JV-1: مدين 5,000.00 ودائن فاضي.",
                reference=Reference(row=1),
            )
        ]
    )
    cells = [str(value) for row in screen._table._data for value in row.values()]
    assert "قيد بطرف واحد" in cells
    assert not any("SINGLE_SIDED_ENTRY" in cell for cell in cells), cells


def test_a_rule_with_no_arabic_name_is_not_printed_in_english() -> None:
    """كود مالوش اسم عربي بيتشال، مش بيتطبع زي ما هو."""
    screen = _screen_with(
        [
            Finding(
                rule_id="SOME_INTERNAL_CODE",
                severity=Severity.NOTE,
                title_ar="",
                detail_ar="ملاحظة.",
                reference=Reference(),
            )
        ]
    )
    cells = [str(value) for row in screen._table._data for value in row.values()]
    assert not any("SOME_INTERNAL_CODE" in cell for cell in cells), cells


def test_the_note_column_does_not_repeat_the_rule_name() -> None:
    """الملاحظة بتحكي اللي حصل، مش بتعيد اسم القاعدة اللي جنبها."""
    screen = _screen_with(
        [
            Finding(
                rule_id="UNBALANCED_ENTRY",
                severity=Severity.ERROR,
                title_ar="قيد غير متوازن",
                detail_ar="القيد JV-2: المدين 0.00 والدائن 51,981.00.",
                reference=Reference(row=2),
            )
        ]
    )
    row = screen._table._data[0]
    assert row["rule"] == "قيد غير متوازن"
    assert row["title"] != row["rule"], "الاسم اتكتب مرتين في نفس الصف"
    assert "51,981.00" in row["title"]
