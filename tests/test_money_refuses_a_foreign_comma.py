"""`as_decimal` بترفض الفاصلة العشرية الأجنبية بدل ما تمسحها.

`fiscal/money.py` كانت بتشيل كل فاصلة على إنها فاصل آلاف، فـ`1500,00` كانت
بترجع `150000` من غير رسالة. النداءات الحالية كلها جاية من صفوف DuckDB وأرقام
داخلية، فالخطر مش فيها — الخطر في النداء الجاي اللي هيمرّر نص كشف خام وهو مش
واخد باله. الباب ده مقفول دلوقتي.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.money import MoneyError, as_decimal


@pytest.mark.parametrize(
    "written",
    ["1500,00", "0,5", "1.234,56", "1,2345", "-1500,00"],
    ids=["two-digits", "half", "european", "four-digits", "negative"],
)
def test_a_decimal_comma_is_refused(written: str) -> None:
    """فاصلة بعدد خانات مش تلاتة = فاصلة عشرية، مش فاصل آلاف."""
    with pytest.raises(MoneyError, match="comma"):
        as_decimal(written)


def test_a_thousands_separator_still_reads() -> None:
    """الفاصلة اللي بتجمّع فعلًا بتتشال زي الأول: 1,234.56 و1,234."""
    assert as_decimal("1,234.56") == Decimal("1234.56")
    assert as_decimal("1,234") == Decimal("1234")
    assert as_decimal("1,234,567") == Decimal("1234567")


def test_the_plain_forms_are_unchanged() -> None:
    """النقطة والأرقام: زي ما كانت.

    الأرقام العربية-الهندية مش مدعومة هنا (`١٢٣٤` بترفض)، وده حالها قبل التغيير
    كمان — قارئ التطبيع `normalization.numbers` هو اللي بيقراها، مش الخزينة.
    """
    assert as_decimal("1234.56") == Decimal("1234.56")
    assert as_decimal(7) == Decimal("7")
    assert as_decimal(Decimal("0.10")) == Decimal("0.10")


def test_float_and_bool_are_still_refused() -> None:
    """الرفض القديم للـfloat والـbool ما اتغيّرش."""
    with pytest.raises(MoneyError, match="float"):
        as_decimal(0.1)
    with pytest.raises(MoneyError):
        as_decimal(True)
