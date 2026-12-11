"""الشاشات اللي بيبني عليها المراجع رقم لازم تقول لو القواعد لسه ما اتراجعتش.

الاختبار بيمشي من مدخل المستخدم: يفتح شاشة الإهلاك والاستحقاقات، يحمّل ملف
سجل أصول حقيقي، ويقرا السطر اللي على الشاشة. مش بيدّي الشاشة كائنًا مصنوعًا
بالإيد — الدرس اللي اتكرر: الاختبار اللي بيصنع المدخل بنفسه بيثبت نص الحكاية.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.assurance import signoff
from omni.assurance.signoff import SignoffError, is_reviewed, load, status_of, unreviewed
from omni.branding.catalog import t
from omni.ui.app import create_app
from omni.ui.shell.assurance_screen import AssuranceScreen
from omni.ui.shell.month_end_screen import MonthEndScreen

ROOT = Path(__file__).resolve().parents[1]
SIGNOFF = ROOT / "docs" / "signoff"

#: سجل أصول صغير بالأعمدة اللي القارئ بيعرفها.
REGISTER = "asset_id,cost,useful_life_months,acquired_on\nA1,12000,60,2024-01-01\n"


@pytest.fixture(scope="module", autouse=True)
def app() -> Any:
    """تطبيق واحد للملف كله."""
    return create_app([])


# ------------------------------------------------------------------ the reader


def test_the_records_are_read_from_the_documents_the_gate_checks() -> None:
    """نفس المجلد اللي البوابة بتقراه، ومفيش نسخة تانية من الحقيقة."""
    assert signoff.root() == SIGNOFF
    assert len(load()) == 20


def test_a_missing_record_counts_as_unreviewed(tmp_path: Path) -> None:
    """تسجيل ناقص = مش مثبت، فالحالة «غير مراجَع» مش «تمام»."""
    assert status_of("audit-nothing", tmp_path) == "unreviewed"
    assert is_reviewed("audit-nothing", tmp_path) is False


def test_a_record_that_changes_to_reviewed_changes_the_answer(tmp_path: Path) -> None:
    """أول ما حد يوقّع، القارئ بيقول «مراجَع» — الحالة مش مخزّنة في مكان تاني."""
    body = (SIGNOFF / "audit-depreciation.md").read_text(encoding="utf-8")
    signed = (
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
        .replace("- **راجعها:** —", "- **راجعها:** محمد حسين")
        .replace("- **معرّف المراجع:** —", "- **معرّف المراجع:** reviewer-example-one")
        .replace("- **تاريخ المراجعة:** —", "- **تاريخ المراجعة:** 2026-12-11")
    )
    (tmp_path / "audit-depreciation.md").write_text(signed, encoding="utf-8")
    assert is_reviewed("audit-depreciation", tmp_path) is True
    assert "audit-depreciation" not in unreviewed(tmp_path)


def test_a_record_with_an_unknown_status_is_refused(tmp_path: Path) -> None:
    """حالة مش من الحالتين اللي A9 بيسميهم بترفض، مش تتقرا على إنها تمام."""
    body = (SIGNOFF / "audit-depreciation.md").read_text(encoding="utf-8")
    (tmp_path / "audit-depreciation.md").write_text(
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** maybe"), encoding="utf-8"
    )
    with pytest.raises(SignoffError, match="حالة غير معروفة"):
        load(tmp_path)


def test_every_record_in_the_tree_has_a_status_a9_allows() -> None:
    """كل التسجيلات اللي في الشجرة على الحالتين، ومعرّفاتها موجودة."""
    records = load()
    assert set(records) >= {"audit-depreciation", "audit-accruals", "tax-eg-vat"}
    assert all(record.status in {"reviewed", "unreviewed"} for record in records.values())


# ------------------------------------------------------------- the screen


def test_the_month_end_screen_says_the_rules_are_unreviewed(tmp_path: Path) -> None:
    """من مدخل المستخدم: حمّل سجل أصول على الشاشة، والسطر لازم يبان."""
    register = tmp_path / "assets.csv"
    register.write_text(REGISTER, encoding="utf-8")
    screen = MonthEndScreen()
    try:
        report = screen.load_assets(register)
        assert report is not None
        note = screen._assets_signoff
        assert note.isHidden() is False
        assert note.text() == t("shell.signoff.unreviewed")
    finally:
        screen.close()


def test_the_note_disappears_once_the_record_is_signed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """وقّع التسجيل، والسطر يمشي — الشاشة بتقرا الحالة مش بتفترضها."""
    signed = tmp_path / "signoff"
    signed.mkdir()
    body = (SIGNOFF / "audit-depreciation.md").read_text(encoding="utf-8")
    (signed / "audit-depreciation.md").write_text(
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
        .replace("- **راجعها:** —", "- **راجعها:** محمد حسين")
        .replace("- **معرّف المراجع:** —", "- **معرّف المراجع:** reviewer-example-one")
        .replace("- **تاريخ المراجعة:** —", "- **تاريخ المراجعة:** 2026-12-11"),
        encoding="utf-8",
    )
    monkeypatch.setattr(signoff, "root", lambda: signed)
    screen = MonthEndScreen()
    try:
        assert screen._assets_signoff.isHidden() is True
        assert screen._assets_signoff.text() == ""
    finally:
        screen.close()


def test_the_vat_card_says_its_pack_is_unreviewed() -> None:
    """كارت ض.ق.م كمان: السطر على الشاشة، ومن غير ما الشاشة تخترع الحالة."""
    screen = AssuranceScreen("light", None)
    try:
        assert screen._vat_signoff.isHidden() is False
        assert screen._vat_signoff.text() == t("shell.signoff.unreviewed")
    finally:
        screen.close()
