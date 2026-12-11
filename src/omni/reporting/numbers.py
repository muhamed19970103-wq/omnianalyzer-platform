"""صيغة الرقم في التقرير المطبوع: السالب بين قوسين، زي ما المحاسب بيقراه.

`omni.branding.money` هي القاعدة الوحيدة لشكل الرقم في البرنامج كله: فاصلة
آلاف، وخانتين عشريتين للفلوس، وحذف الأصفار الزايدة لغير الفلوس. المكان ده
بيضيف عليها حاجة واحدة خاصة بالورق: الرقم السالب بيتطبع بين قوسين،
``(1,250.00)`` بدل ``-1,250.00``.

القوسين مش زينة. صفحة التقرير بتتصوّر وبتتطبَع أبيض وأسود، والقوسين بيفضلوا
مقروئين بعد التصوير، والأحمر بيختفي. والأرقام غير الفلوس (فرق نسبة مثلًا)
بيفضل ليها السالب، لأنه أوضح في القراءة السريعة ومش عُرف محاسبي.
"""

from __future__ import annotations

from typing import Any

from omni.branding.money import is_money, number_text
from omni.format.numbers import LRM

__all__ = ["report_number"]


def report_number(value: Any, unit: str = "", column: str = "") -> str:
    """الرقم زي ما بيتطبع على الورق: القاعدة العامة، والسالب بين قوسين لو فلوس."""
    text = number_text(value, unit, column)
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
