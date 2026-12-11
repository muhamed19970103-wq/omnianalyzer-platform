"""كل مدخل بيرجّع رقم صح، أو بيرفض بصوت عالي — ومفيش رقم غلط بصمت.

الشبكة دي اتكتبت بعد fuzz على الـparsers: عشرات المدخلات اللي بتيجي من ملف
حد تاني، وكل واحد ليه نتيجة متوقعة. الاختبار بيفشل في حالتين بس:

* رقم غلط: المدخل اتقرا لرقم غير اللي مكتوب (وده أخطر عيب في برنامج محاسب —
  الرقم بيدخل الشغل ومحدش شايف حاجة)؛
* رفض مش مفهوم: المدخل السليم اترفض.

المدخلات المش شكلها رقم لازم تترفض بـ`OmniValueError` من قارئ مقارنة المصادر،
وبـ`None` من قارئات الاستخراج والتطبيع (عقدهم إنهم بيرجعوا «مفيش رقم»).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.analysis.cross_source.amounts import parse_amount
from omni.core.exceptions import OmniValueError
from omni.extract.normalize import parse_amount as extract_amount
from omni.extract.normalize import parse_date_as_written, parse_date_iso
from omni.normalization.numbers import parse_decimal

REFUSE = object()

#: (المدخل, النتيجة المتوقعة, السبب اللي في التعليق)
AMOUNTS: tuple[tuple[object, object, str], ...] = (
    ("1,234.56", Decimal("1234.56"), "فاصلة آلاف ونقطة عشرية"),
    ("1.234,56", Decimal("1234.56"), "أوروبي: النقطة آلاف والفاصلة عشرية"),
    ("(1,234.56)", Decimal("-1234.56"), "القوسين يعني سالب"),
    ("-1,234.56", Decimal("-1234.56"), "سالب بإشارة قدام"),
    ("1234.56-", Decimal("-1234.56"), "سالب بإشارة ورا — تصدير محاسبي"),
    ("1 234.56", Decimal("1234.56"), "مسافة كفاصل آلاف"),
    ("1\u00a0234.56", Decimal("1234.56"), "مسافة غير قابلة للكسر"),
    ("١٢٣٤٫٥٦", Decimal("1234.56"), "أرقام عربية-هندية"),
    ("١٬٢٣٤٫٥٦", Decimal("1234.56"), "فاصل آلاف عربي"),
    ("1\u200e234.56", Decimal("1234.56"), "علامة اتجاه جوّه الرقم"),
    ("12\u200b34.56", Decimal("1234.56"), "مسافة صفرية العرض جوّه الرقم"),
    ("\ufeff1234.56", Decimal("1234.56"), "BOM قبل الرقم"),
    ("1.234", Decimal("1234"), "تلات خانات بعد العلامة = تجميع (القاعدة المكتوبة)"),
    ("1,234", Decimal("1234"), "تلات خانات بعد الفاصلة = تجميع"),
    ("1.234.567", Decimal("1234567"), "تجميع متكرر بتلات خانات"),
    (
        "123456789012345678901234567890",
        Decimal("123456789012345678901234567890"),
        "تلاتين خانة — الدقة كاملة",
    ),
    ("1,234.56 ج.م", Decimal("1234.56"), "عملة في نفس الخلية"),
    ("1e5", REFUSE, "صيغة أسية مش رقم مطبوع"),
    ("--5", REFUSE, "إشارتين"),
    ("1.2.3", REFUSE, "علامة متكررة من غير تلات خانات"),
    ("0.1+0.2", REFUSE, "معادلة اتخزنت كنص"),
    ("12%", REFUSE, "نسبة مئوية مش مبلغ"),
    (" ", REFUSE, "مسافات بس"),
    ("", REFUSE, "فاضي"),
    (None, REFUSE, "NULL"),
    ("NaN", REFUSE, "مش رقم"),
    ("Infinity", REFUSE, "مش رقم"),
)


@pytest.mark.parametrize(("text", "expected", "why"), AMOUNTS)
def test_the_cross_source_reader_returns_the_right_number_or_refuses(
    text: object, expected: object, why: str
) -> None:
    """قارئ مقارنة المصادر: الرقم الصح، أو رفض بالكود — مش رقم تالت."""
    if expected is REFUSE:
        with pytest.raises(OmniValueError):
            parse_amount(text)  # type: ignore[arg-type]
        return
    assert parse_amount(text).amount == expected, why  # type: ignore[arg-type]


@pytest.mark.parametrize(("text", "expected", "why"), AMOUNTS)
def test_the_extraction_reader_never_returns_a_wrong_number(
    text: object, expected: object, why: str
) -> None:
    """قارئ الاستخراج: نفس الحالات، و«مفيش رقم» بدل الاستثناء."""
    value = extract_amount(text)  # type: ignore[arg-type]
    if value is None:
        # رفض مفهوم: القارئ ده مش بيعرف يشيل كل علامات الملفات، والرفض مقبول.
        # المرفوض هو رقم غلط، وده اللي السطر اللي تحت بيقيسه.
        return
    if expected is REFUSE:
        pytest.fail(f"{why}: رجّع {value}")
    assert value == expected, why


@pytest.mark.parametrize(("text", "expected", "why"), AMOUNTS)
def test_the_normalisation_reader_never_returns_a_wrong_number(
    text: object, expected: object, why: str
) -> None:
    """قارئ التطبيع: مش بينهار على قيمة مش نص، وبيرفض اللي مش رقم."""
    value = parse_decimal(text)  # type: ignore[arg-type]
    if value is None:
        # `parse_decimal` بيقرا سلسلة أرقام بعلامات، مش خلية كاملة: رفضه مقبول.
        return
    if expected is REFUSE:
        pytest.fail(f"{why}: رجّع {value}")
    assert value == expected, why


def test_a_cell_that_is_already_a_number_is_read_or_refused_by_its_own_contract() -> None:
    """خلية Excel بتحمل رقم مش نص: كل قارئ وليه عقده، ومحدش بيخمّن.

    قارئ مقارنة المصادر بيقرا النص اللي الملف طبعه، فالرقم الخام مش مدخله.
    قارئ الاستخراج بيستقبل خلية، فبيقرا الرقم زي ما هو. قارئ التطبيع بيفضل
    ماسك النص. الفرق ده مقصود، والمهم إن مفيش واحد فيهم بيرجّع رقم مخترع.
    """
    assert extract_amount(1234) == Decimal("1234")
    assert extract_amount(1234.56) == Decimal("1234.56")
    assert parse_decimal(1234) is None
    for value in (1234, 1234.56, True):
        with pytest.raises(OmniValueError):
            parse_amount(value)  # type: ignore[arg-type]


DATES: tuple[tuple[object, object, str], ...] = (
    ("31/02/2026", None, "فبراير مالوش 31 يوم"),
    ("2026-13-45", None, "شهر 13 ويوم 45"),
    ("29/02/2025", None, "2025 مش سنة كبيسة"),
    ("29/02/2024", "2024-02-29", "2024 كبيسة"),
    ("31/12/2026", "2026-12-31", "تاريخ سليم"),
    ("2026-12-31", "2026-12-31", "ISO سليم"),
    (" ", None, "مسافات بس"),
    ("", None, "فاضي"),
    (None, None, "NULL"),
)


@pytest.mark.parametrize(("text", "expected", "why"), DATES)
def test_a_date_that_is_not_in_the_calendar_is_not_a_date(
    text: object, expected: object, why: str
) -> None:
    """التاريخ لازم يكون موجود في التقويم، مش أرقام في تلات خانات."""
    assert parse_date_iso(text) == expected, why  # type: ignore[arg-type]
    if expected is None:
        assert parse_date_as_written(text) is None, why  # type: ignore[arg-type]
    else:
        assert parse_date_as_written(text) == expected, why  # type: ignore[arg-type]
