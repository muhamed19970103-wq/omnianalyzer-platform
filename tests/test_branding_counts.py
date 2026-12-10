"""صياغة العدّ بالعربي: المفرد والمثنى والجمع، والأرقام العربية.

الكلمة دي بتظهر لمحمد في سطر الحصيلة، فـ«3 فترة» عيب مش تفصيلة.
"""

from __future__ import annotations

import pytest

from omni.branding.catalog import CatalogError
from omni.branding.counts import arabic_digits, count_of

KEY = "shell.assurance.vat.periods"

#: المتوقع لكل عدد. الأرقام العربية مكتوبة بترميز يونيكود عشان الملف يفضل
#: مقروء لأي أداة، ومفيش لبس بينها وبين الحروف اللاتينية.
EXPECTED = {
    1: "فترة واحدة",
    2: "فترتين",
    3: "\u0663 فترات",
    10: "\u0661\u0660 فترات",
    11: "\u0661\u0661 فترة",
    99: "\u0669\u0669 فترة",
    100: "\u0661\u0660\u0660 فترة",
    101: "\u0661\u0660\u0661 فترة",
    103: "\u0661\u0660\u0663 فترات",
}


@pytest.mark.parametrize(("number", "expected"), sorted(EXPECTED.items()))
def test_every_count_takes_its_own_form(number: int, expected: str) -> None:
    """من 1 لـ103: كل عدد بصيغته، وبأرقام عربية."""
    assert count_of(number, KEY) == expected


def test_digits_are_arabic() -> None:
    """الرقم في الشاشة عربي، زي النص اللي حواليه."""
    assert arabic_digits(0) == "\u0660"
    assert arabic_digits(1234) == "\u0661\u0662\u0663\u0664"


def test_a_missing_form_raises_instead_of_printing_a_placeholder() -> None:
    """مفتاح ناقص بيوقف، مش بيطبع `{count}` على الشاشة."""
    with pytest.raises(CatalogError):
        count_of(5, "shell.assurance.vat.no_such_noun")
