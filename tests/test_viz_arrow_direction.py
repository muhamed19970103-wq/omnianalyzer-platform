"""السهم في تسمية الرسم بيشاور في اتجاه القراءة، مش عكسها.

`الإيرادات→الخدمات` بيتكتب زي ما جه من البيانات، وخوارزمية bidi بتعكس الأقواس
مش الأسهم: في فقرة عربية الكلمة الأولى على اليمين والسهم بيفضل شايل معناه
«لليمين»، فالقارئ بيقابل سهم بيرجّعه لورا. الحل في `shape`: التسمية العربية
بتاخد السهم الشمال، واللاتينية بتاخد اليمين زي ما هي.
"""

from __future__ import annotations

import re
from pathlib import Path

from omni.viz.shaping import LEFTWARDS, RIGHTWARDS, _arrow_for, shape

ROOT = Path(__file__).resolve().parents[1]
VIZ = ROOT / "src" / "omni" / "viz"


def test_an_arabic_label_gets_the_arrow_that_points_forward() -> None:
    """«الإيرادات→الخدمات» عربي، فالسهم بيتقلب لشمال."""
    shaped = shape("الإيرادات→الخدمات")
    assert LEFTWARDS in shaped
    assert RIGHTWARDS not in shaped


def test_a_latin_label_keeps_the_rightwards_arrow() -> None:
    """«Revenue→Services» لاتيني، فالسهم بيفضل يمين."""
    assert shape("Revenue→Services", direction="ltr") == "Revenue→Services"


def test_an_arabic_label_without_an_arrow_is_untouched() -> None:
    """التسمية اللي مفيهاش سهم ما بتتغيّرش."""
    assert shape("المبيعات") == "المبيعات"


def test_the_helper_reads_the_text_and_not_the_caller() -> None:
    """القرار على النص نفسه: عربي ← ، لاتيني →."""
    assert _arrow_for("الإيرادات→الخدمات") == "الإيرادات←الخدمات"
    assert _arrow_for("Revenue→Services") == "Revenue→Services"


def test_no_literal_rightwards_arrow_is_left_in_the_drawing_code() -> None:
    """الرسم مبقى فيه سهم مكتوب بالحرف: كله بيمر على `shape`/`arrow_for`."""
    pattern = re.compile(RIGHTWARDS)
    offenders = [
        f"{path.name}:{number}"
        for path in sorted(VIZ.glob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if pattern.search(line)
    ]
    assert not offenders, "a rightwards arrow is written literally in the drawing code: " + (
        ", ".join(offenders)
    )
