"""صيغة الرقم في التقرير المطبوع: السالب بين قوسين، زي ما المحاسب بيقراه.

`omni.branding.money` هي القاعدة الوحيدة لشكل الرقم في البرنامج كله: فاصلة
آلاف، وخانتين عشريتين للفلوس، وحذف الأصفار الزايدة لغير الفلوس. المكان ده
بيضيف عليها حاجة واحدة خاصة بالورق: الرقم السالب بيتطبع بين قوسين،
``(1,250.00)`` بدل ``-1,250.00``.

**الحد بين الورق والشاشة (مقصود، واتكتب هنا مرة واحدة):** الورق بيحاذي
عموده، فالرقم غير المالي بيتطبع بخانتين حتى لو القيمة مش محتاجة
(`12.5` → `12.50`)، لأن عمود فيه `5.333333` جنب `7,500.00` اترفع عليه
ملاحظة من عميل (RP-53). الشاشة بتعرض القيمة زي ما هي (`12.5`)، لأن الصفر
الزايد على شاشة بيدّعي دقة مش موجودة. الاتنين صح في سطحهم: الفرق مش في
التقريب ولا في القاعدة، في **مين بيحاذي لمين**.

القوسين مش زينة. صفحة التقرير بتتصوّر وبتتطبَع أبيض وأسود، والقوسين بيفضلوا
مقروئين بعد التصوير، والأحمر بيختفي. والأرقام غير الفلوس (فرق نسبة مثلًا)
بيفضل ليها السالب، لأنه أوضح في القراءة السريعة ومش عُرف محاسبي.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from omni.branding.money import is_money, number_text
from omni.format.numbers import LRM
from omni.format.numbers import number_text as _by_kind

__all__ = ["column_places", "report_number"]

#: أقصى خانات عشرية في عمود: نفس سقف القاعدة الموحّدة.
MAX_COLUMN_PLACES: int = 6


def _shown_places(value: Any, *, money: bool) -> int:
    """الخانات اللي القاعدة نفسها بتستخدمها للقيمة دي لوحدها.

    مش سقف: ``0.0035`` محتاجة أربع خانات عشان ما تتقريش صفر، و``5.333333``
    بتاخد خانتين لأن الزيادة مش بتفرق أكتر من ١٪. العمود بياخد أوسع واحدة
    فيهم، فكل خاناته بتطلع بنفس الشكل.
    """
    shown = _by_kind(value, "money" if money else "number", min_places=2)
    _whole, dot, fraction = shown.partition(".")
    if not dot:
        return 0
    digits = ""
    for character in fraction:
        if not character.isdigit():
            break
        digits += character
    return len(digits)


def column_places(values: Iterable[Any], *, money: bool = False) -> int:
    """خانات العمود كله: صيغة واحدة لكل خاناته.

    عمود فيه ``1,250,000`` جنب ``1,249,875.50`` بيقرو كأنهم رقمين من تقريرين،
    والشاشة بتقول ``1,250,000.00``. الخانات بتتحسب من أوسع قيمة في العمود
    بقاعدة الورق نفسها، فكل خانات العمود بتطلع بنفس الشكل، والعدد الصحيح
    بيفضل عدد.
    """
    widest = 0
    for value in values:
        widest = max(widest, _shown_places(value, money=money))
    return min(widest, MAX_COLUMN_PLACES)


def report_number(
    value: Any, unit: str = "", column: str = "", *, places: int | None = None
) -> str:
    """الرقم زي ما بيتطبع على الورق: القاعدة العامة، والسالب بين قوسين لو فلوس.

    ``places`` بيقفل خانات العمود كله على رقم واحد (`column_places`)، وده اللي
    بيمنع رقمين بصيغتين في نفس العمود.
    """
    # خانتين محبوسين على الورق (RP-53)، والفلوس عندها خانتينها أصلًا.
    text = number_text(value, unit, column, min_places=2, places=places)
    if not is_money(unit, column):
        return text
    # الإشارة على الشاشة بتيجي بعد علامة اتجاه (`\u200e-`)، والقوسين على الورق
    # بيحلّوا محلها: `(1,250.00)`. من غير ما نشيل العلامة مع الإشارة، الفحص
    # `startswith("-")` بيفوّت السالب وبيطبع `\u200e-1,250.00` في التقرير.
    if text.startswith(LRM + "-"):
        return f"({text[len(LRM) + 1 :]})"
    if text.startswith("-"):
        return f"({text[1:]})"
    return text
