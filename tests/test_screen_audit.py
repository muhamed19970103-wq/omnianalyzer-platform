"""مفيش رقم على أي شاشة غير اللي جه من الجدول.

العيب اللي الاختبار ده بيحرسه: شاشة «اللوحات» كانت بتعرض أربع كروت بأرقام
مكتوبة في الكود، وموديل بيرفض كل استعلام عبّاهم بنفس الأرقام — يعني الشاشة ما
سألتش الداتا أصلًا. المحاسب بيقرا الرقم ده على إنه دفتره.

`scripts/audit_screens.py` بيفحص الاتنين: نص مكتوب في الكود بيتحط في widget،
وشاشات مبنية على جدول كل استعلاماته بتفشل. الاختبار ده بيشغّل الفحص جوه السويت،
فالرجوع لنفس العيب بيفشّل اختبار مش مراجعة.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from scripts.audit_screens import audit

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "scripts" / "screen-audit-baseline.json"


@pytest.fixture(scope="module")
def report() -> dict[str, object]:
    """The audit's report, run once for both passes."""
    return audit(ROOT / "src" / "omni" / "ui", BASELINE)


def test_no_screen_types_a_figure_into_the_code(report) -> None:
    """مفيش رقم مكتوب بالإيد بيتحط في widget في أي شاشة."""
    assert report["literals"] == []


def test_no_screen_shows_a_figure_when_the_table_cannot_be_read(report) -> None:
    """شاشة على جدول كل استعلاماته بتفشل ما بتعرضش أي قياس منسّق."""
    assert report["runtime"] == []


def test_the_baseline_only_carries_true_statements(report) -> None:
    """الاستثناءات في الـbaseline ليها سبب، ومش أرقام عن الداتا."""
    allowed = report["allowed"]
    assert isinstance(allowed, dict)
    for text, reason in allowed.items():
        assert reason.strip(), f"{text} في الـbaseline من غير سبب"
