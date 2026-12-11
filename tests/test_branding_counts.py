"""صياغة العدّ بالعربي: المفرد والمثنى والجمع، والأرقام لاتينية في الواجهة.

الكلمة دي بتظهر لمحمد في سطر الحصيلة، فـ«3 فترة» هو الصح: الرقم زي ما هو
`1234567890` في كل الشاشات، والكلمة حواليه عربية.

الافتراضي في `count_of` فضل عربي-هندي لأن التقارير المطبوعة بتفضل على العربي-الهندي،
والواجهة بتطلب `latin=True` صريح. الاختبارين تحت بيقفلوا الحالتين، فما حدش يقدر
يغيّر واحدة منهم من غير ما التاني تبان.
"""

from __future__ import annotations

import pytest

from omni.branding.catalog import CatalogError
from omni.branding.counts import arabic_digits, count_of

KEY = "shell.assurance.vat.periods"

#: اللي بيشوفه القارئ على الشاشة: الكلمة بصيغتها، والرقم لاتيني `3` مش `٣`.
ON_SCREEN = {
    1: "فترة واحدة",
    2: "فترتين",
    3: "3 فترات",
    10: "10 فترات",
    11: "11 فترة",
    99: "99 فترة",
    100: "100 فترة",
    101: "101 فترة",
    103: "103 فترات",
}

#: الافتراضي، اللي بيستخدمه التقرير المطبوع. الأرقام العربية مكتوبة بترميز
#: يونيكود عشان الملف يفضل مقروء لأي أداة، ومفيش لبس بينها وبين الحروف اللاتينية.
IN_PRINT = {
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


@pytest.mark.parametrize(("number", "expected"), sorted(ON_SCREEN.items()))
def test_every_count_on_screen_takes_its_own_form_in_latin_digits(
    number: int, expected: str
) -> None:
    """من 1 لـ103 على الشاشة: كل عدد بصيغته، وبأرقام لاتينية."""
    assert count_of(number, KEY, latin=True) == expected


@pytest.mark.parametrize(("number", "expected"), sorted(IN_PRINT.items()))
def test_the_printed_default_stays_arabic_indic(number: int, expected: str) -> None:
    """نفس الصيغ من غير `latin`: التقرير المطبوع على العربي-الهندي زي ما هو."""
    assert count_of(number, KEY) == expected


def test_the_converter_is_still_there_for_the_places_that_ask_for_it() -> None:
    """`arabic_digits` باقية كدالة، بس `count_of` مش بتستخدمها في الواجهة.

    اللي بيشوف الشاشة لازم يشوف `3`، والدالة دي موجودة لأي مكان لسه بيتحول
    فيه النص بالكامل، مش للعدّ.
    """
    assert arabic_digits(0) == "\u0660"
    assert arabic_digits(1234) == "\u0661\u0662\u0663\u0664"


def test_a_missing_form_raises_instead_of_printing_a_placeholder() -> None:
    """مفتاح ناقص بيوقف، مش بيطبع `{count}` على الشاشة."""
    with pytest.raises(CatalogError):
        count_of(5, "shell.assurance.vat.no_such_noun")
