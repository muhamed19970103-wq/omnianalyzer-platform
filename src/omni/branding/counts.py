"""صياغة العدّ بالعربي: واحد، اتنين، من 3 لـ10، ومن 11 لفوق.

جملة فيها رقم واسم لازم تتفق: «فترة واحدة»، «فترتين»، «3 فترات»، «11 فترة».
قالب واحد فيه `{count}` بيدّي «3 فترة» - ودي كلمة مكسورة بيقراها محمد على
الشاشة، مش تفصيلة.
"""

from __future__ import annotations

from omni.branding.catalog import t

__all__ = ["arabic_digits", "count_of"]

#: حدود الصيغ: 2 مثنى، ومن 3 لـ10 جمع.
_DUAL = 2
_FEW_MIN = 3
_FEW_MAX = 10

#: الأرقام اللي بيحوّل لها `arabic_digits`. مش المسار الافتراضي: البرنامج
#: بيكتب أرقام لاتينية (`1234567890`) في كل مكان، والدالة دي بتفضل متاحة
#: لمن يستدعيها صريح.
_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def arabic_digits(number: int) -> str:
    """الرقم بأرقام عربية. مش الافتراضي — الافتراضي لاتيني."""
    return str(int(number)).translate(_ARABIC_DIGITS)


def count_of(number: int, key: str, *, latin: bool = False) -> str:
    """الاسم مع عدده، بصيغته الصح، من مفاتيح `key.one/.two/.few/.many`.

    القاعدة: 1 مفرد، 2 مثنى، 3-10 جمع، 11-99 مفرد منصوب، وما فوقهم بيتحدد
    بآخر رقمين (100 «فترة»، 103 «فترات»).

    `latin=True` بيكتب الرقم لاتيني، وده اللي الواجهة بتطلبه: «٥٠» العربي-الهندي
    في حجم صغير بيتقري «٠». التقارير المطبوعة بتفضل على العربي-الهندي.
    """
    total = abs(int(number))
    remainder = total % 100
    if total == 1:
        return t(f"{key}.one")
    if total == _DUAL:
        return t(f"{key}.two")
    written = str(total) if latin else arabic_digits(total)
    if _FEW_MIN <= remainder <= _FEW_MAX:
        return t(f"{key}.few", count=written)
    return t(f"{key}.many", count=written)
