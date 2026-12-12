"""قاعدة واحدة لصيغة الرقم في البرنامج كله.

الجدول والمحور والملصق والكارت والتقرير بيقروا كلهم من هنا، فمستحيل رقم واحد
يظهر بشكل على شاشة وبشكل تاني جنبه. قبل كده كان فيه خمس دوال تنسيق وتلات
مواضع تحويل للأرقام العربية، وده اللي خلّى صف واحد فيه رقمين بنظامين.

نظام الأرقام مفتاح واحد: ``NUMERALS``. «latin» بيكتب 505,000.00، و«arabic»
بيكتب ٥٠٥,٠٠٠.٠٠. التحويل بيحصل جوه الدالة دي وبس.

وقاعدة تانية مش قابلة للتفاوض: الرقم ما يتقرّبش لصفر. قيمة 0.003785 مش صفر،
فلو التقريب هيطلع «0.00» بنزود الدقة لحد ما أول رقم معنوي يبان. صفر كدّاب في
برنامج محاسب أسوأ من رقم غلط: الرقم الغلط بيلفت النظر، والصفر بيمشي.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final

__all__ = [
    "DASH",
    "KINDS",
    "NUMERALS",
    "number_text",
    "numerals",
    "set_numerals",
    "to_numerals",
]

#: المفتاح الوحيد لنظام الأرقام في البرنامج كله: «latin» أو «arabic».
NUMERALS: str = "latin"

#: الأنواع اللي بيفهمها ``number_text``.
KINDS: Final[tuple[str, ...]] = ("money", "number", "percent", "count")


def percent_signs() -> tuple[str, ...]:
    """The signs a percentage is written with, for code that has to strip one.

    A rate read from a register arrives as «25%» or «25٪», and the cast needs the
    number alone. The signs live here so no other module writes one by hand.
    """
    return tuple(_PERCENT_SIGN.values())


#: الأرقام العربية-الهندية، والعلامة اللي بتربط بين النظامين.
_ARABIC_DIGITS: Final[str] = "٠١٢٣٤٥٦٧٨٩"
_LATIN_DIGITS: Final[str] = "0123456789"
_PERCENT_SIGN: Final[dict[str, str]] = {"latin": "%", "arabic": "٪"}

#: اللي بيتكتب لما مفيش رقم أصلًا (مش صفر).
DASH: Final[str] = "\u2014"

#: علامة اتجاه الكتابة من الشمال. الإشارة السالبة في واجهة RTL مش مضمونة تفضل
#: على شمال الرقم: من غير العلامة دي، `-100.00` ممكن يتقري `100.00-`.
LRM: Final[str] = "\u200e"

#: الدقة الافتراضية لغير الفلوس، وأقصاها.
_TWO_DECIMALS: Final[int] = 2

#: أبعد خانة ممكن نوصلها وإحنا بندوّر على أول رقم معنوي.
_MAX_PLACES: Final[int] = 12
_MOST_DECIMALS: Final[int] = 6

#: أقصى نسبة من قيمة الرقم مسموح تخسرها عشان تقرّب لخانتين (١٪).
_MAX_LOSS: Final[Decimal] = Decimal("0.01")


def numerals() -> str:
    """نظام الأرقام الحالي."""
    return NUMERALS


def set_numerals(value: str) -> None:
    """يغيّر نظام الأرقام في البرنامج كله من مكان واحد."""
    global NUMERALS  # noqa: PLW0603 - مفتاح واحد للبرنامج كله، ومحدش بيغيّره غير هنا
    if value not in ("latin", "arabic"):
        raise ValueError(f"numerals must be 'latin' or 'arabic', not {value!r}")
    NUMERALS = value


def to_numerals(value: Any) -> str:
    """نص بأرقام النظام الحالي. التحويل الوحيد في البرنامج كله.

    الرقم العشري بيتكتب بصيغة عادية مش بصيغة أس: `str(Decimal("1E+3"))` هي
    `'1E+3'`، و`str(Decimal("0.0000001"))` هي `'1E-7'`، والاتنين بيتطبعوا على
    الشاشة زي ما هما. الصيغة العادية أول، وبعدها تحويل الأرقام.
    """
    if isinstance(value, Decimal) or (isinstance(value, float) and "e" in str(value).lower()):
        text = format(value, "f")
    else:
        text = str(value)
    if NUMERALS == "latin":
        return text
    table = str.maketrans(_LATIN_DIGITS, _ARABIC_DIGITS)
    return text.translate(table)


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        # `True` و`False` مش أرقام: `str(True)` هي `'True'`، والتحويل بيرمي
        # استثناء، فالنتيجة شرطة. `format_number(True) == '1'` سلوك قديم بيخمّن
        # إن البوليان عدد؛ الشاشة مش عارفة تعرض «صح» كرقم، فبتقول «مفيش قيمة».
        # ملاحظة: `False` برضه مش صفر — الشرطة هي الجواب الصح للاتنين.
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not number.is_finite():
        return None
    return number


def _rounded(number: Decimal, places: int) -> Decimal:
    """تقريب نص العرض بنفس قاعدة العرض، وإلا الرقم المعروض يختلف عن المقيس."""
    return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _places_for(number: Decimal, base: int = _TWO_DECIMALS) -> int:
    """كام خانة عشرية يستحق الرقم.

    `base` خانة، إلا لو هما هيخسروا أكتر من ١٪ من قيمة الرقم: ساعتها ست خانات
    (بحذف الأصفار الزايدة). 0.125 بتخسر ٤٪ فبتاخد ست، و5.333333 بتخسر ٠٫٠٦٪
    فبتفضل خانتين. النسبة بتستعمل نفس القاعدة بـ`base=1`.
    """
    few = _rounded(number, base)
    if number == 0 or abs(number - few) / abs(number) <= _MAX_LOSS:
        return base
    return _MOST_DECIMALS


def _significant_places(number: Decimal) -> int:
    """أول خانة فيها رقم معنوي: أقل دقة بتخلي الرقم يبان مش صفر."""
    places = _TWO_DECIMALS
    while places < _MAX_PLACES and _rounded(number, places) == 0:
        places += 1
    return places


def _grouped(number: Decimal, places: int, *, grouped: bool) -> str:
    """الرقم بنص، بفاصلة آلاف أو من غيرها."""
    if grouped:
        return f"{number:,.{places}f}"
    return f"{number:.{places}f}"


def _capped_number(number: Decimal, max_places: int, *, grouped: bool) -> str:
    """رقم بسقف خانات: مش صفر، ولا أكتر من السقف."""
    if number == number.to_integral_value():
        return to_numerals(_with_sign(_grouped(number, 0, grouped=grouped)))
    shown_places = min(_places_for(number), max_places)
    if _rounded(number, shown_places) == 0:
        shown_places = min(_significant_places(number), max_places)
    if _rounded(number, shown_places) == 0:
        smallest = _grouped(Decimal(1).scaleb(-max_places), max_places, grouped=False)
        if number < 0:
            # السالب اللي اتقرّب لصفر أكبر من أصغر رقم ممكن، مش أصغر منه.
            return ">" + to_numerals("-" + smallest)
        return "<" + to_numerals(smallest)
    body = _grouped(_rounded(number, shown_places), shown_places, grouped=grouped)
    if shown_places > _TWO_DECIMALS and "." in body:
        body = body.rstrip("0").rstrip(".")
    return to_numerals(_with_sign(body))


def number_text(  # noqa: PLR0911, PLR0912 - قاعدة واحدة لصيغة الرقم، متفرّقة على مكان واحد
    value: Any,
    kind: str | None = "number",
    *,
    places: int | None = None,
    grouped: bool = True,
    unit: str = "",
    column: str = "",
    max_places: int | None = None,
    min_places: int = 0,
) -> str:
    """الرقم بصيغة البرنامج الوحيدة.

    ``kind`` واحد من ``KINDS``:
      money   فلوس: خانتين، فاصلة آلاف، والسالب بإشارة ناقص على الشمال.
      number  رقم عادي: العدد الصحيح بلا خانات، وغيره بقاعدة الخسارة.
      percent نسبة: **المدخل نسبة جاهزة** — `12.25` يعني ١٢٫٢٥٪، مش ٠٫١٢٢٥.
              العلامة جزء من الرقم، والسالب بيفضل سالب (`-5` → `-5.0%`).
              من غير `places`: خانة واحدة، إلا لو هيخسروا أكتر من ١٪ من القيمة
              فبتزيد لست (بحذف الأصفار الزايدة): `25` → `25.0%` و`0.25` →
              `0.25%`. `places` صريح بيكسب دايمًا، حتى لو `places=0`.
      count   عدّ: عدد صحيح بفاصلة آلاف.

    البوليان مش رقم: `True` و`False` بيرجّعوا شرطة `—`، لأن الشاشة مش عارفة
    تعرض «صح» كرقم، والشرطة بتفضح المستدعي اللي بيعدّي flag لدالة أرقام بدل ما
    تخبّيه كـ`1`. (`sum([True, False])` بيرجّع `1` عادي — الخطر في التمرير المباشر.)

    ``min_places`` أقل خانات تتحبس للرقم (مش الفلوس): الورق بيحاذي عموده
    فبيطلب خانتين، والشاشة بتعرض القيمة زي ما هي فبتسيب الصفر الزايد يتشال.
    الحد بين السطحين مش هنا — الشرح في `omni.reporting.numbers`.

    ``max_places`` بيسقّف الخانات في مكان ضيق (خلية صغيرة على الشاشة): دقة
    كفاية لأول رقم معنوي، وبحد أقصى الرقم اللي المستدعي بيحدده. ولو أول رقم
    معنوي أبعد من السقف، النص بيقول «<أصغر رقم ممكن» بدل ما يتقرّب لصفر.
    """
    if kind is None:
        # استيراد جوّه الدالة: branding.money بيستورد الملف ده، فالاستيراد
        # فوق هيبقى دورة.
        from omni.branding.money import is_money  # noqa: PLC0415

        kind = "money" if is_money(unit, column) else "number"
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")

    if value is None or value == "":
        return DASH
    # النص بيتفهم أو بيطلع شرطة. طبعه زي ما هو معناه إن «التحويل في مكان
    # واحد» مش صحيح لأي مستدعي مرّر نص: `'1500,00'` و`'abc'` كانوا بيوصلوا
    # للشاشة زي ما هم.

    number = _decimal(value)
    if number is None:
        return DASH

    if kind == "count":
        rounded = _rounded(number, 0)
        if rounded == 0:
            # -0.4 بيتقرّب لصفر: صفر بإشارة سالبة بيتقري اتجاه مش موجود.
            return to_numerals("0")
        body = _grouped(rounded, 0, grouped=grouped)
        return to_numerals(body)

    if kind == "percent":
        if places is None:
            # النسبة بتتبع نفس قاعدة الخسارة، بس بأساس خانة واحدة: 0.25 بخانة
            # واحدة تخسر ٢٠٪ فبتاخد ست (و0.25% مش 0.3%)، و25 بتفضل 25.0%.
            shown_places = _places_for(number, 1)
            if number != 0 and _rounded(number, shown_places) == 0:
                shown_places = _significant_places(number)
        else:
            # المستدعي طلب خانات بعينها، وطلبه بيكسب: `places=0` معناها «٠ خانات».
            shown_places = places
        rounded = _rounded(number, shown_places)
        if rounded == 0:
            if number != 0 and places is None:
                # نسبة أصغر من أي خانة ممكنة: صفر كدّاب، والشرطة تقول الحقيقة.
                return DASH
            body = _grouped(Decimal(0), shown_places, grouped=False)
            return to_numerals(body) + _PERCENT_SIGN[NUMERALS]
        body = _grouped(abs(rounded), shown_places, grouped=False)
        if places is None and shown_places > 1 and "." in body:
            body = body.rstrip("0").rstrip(".")
        sign = "-" if rounded < 0 else ""
        return to_numerals(sign + body) + _PERCENT_SIGN[NUMERALS]

    if kind == "money":
        shown_places = money_places(unit) if places is None else places
        body = _grouped(abs(_rounded(number, shown_places)), shown_places, grouped=grouped)
        if set(body) <= set("0.,"):
            # -0.004 بيتقرّب `0.00`: صفر بإشارة سالبة بيتقري اتجاه مش موجود،
            # وعمود الفلوس خانتين ثابتين. الصفر بيتكتب بلا إشارة.
            return to_numerals(body)
        # الإشارة على الشمال، مش قوسين: القوس بيتقري في RTL كأنه نص حوالين الرقم،
        # ومحمد طلب `-100.00` صريح. العلامة بتتكتب قبل الرقم فتفضل على شماله.
        text = f"{LRM}-{body}" if number < 0 else body
        return to_numerals(text)

    # kind == "number": نفس علامة الاتجاه اللي في فرع الفلوس، عشان الإشارة
    # تفضل على شمال الرقم لما السطر يتعرض RTL (`display()` في الـPDF). من غيرها
    # `-3,250.25` بيتطبع «3,250.25-» في الـPDF و«-3,250.25» في الوورد.
    if max_places is not None and places is None:
        return _capped_number(number, max_places, grouped=grouped)
    if places is not None:
        shown_places = places
        if number != 0 and _rounded(number, shown_places) == 0:
            # الخانات المطلوبة مش كفاية لأول رقم معنوي: الرقم بيبان، ما بيتقرّبش لصفر.
            shown_places = max(shown_places, min(_significant_places(number), MAX_EXACT_PLACES))
        body = _grouped(_rounded(number, shown_places), shown_places, grouped=grouped)
        return to_numerals(_with_sign(body))
    if number == number.to_integral_value():
        if number == 0:
            return to_numerals("0")
        return to_numerals(_with_sign(_grouped(number, 0, grouped=grouped)))
    shown_places = max(_places_for(number), min_places)
    if _rounded(number, shown_places) == 0:
        shown_places = max(_significant_places(number), min_places)
    rounded = _rounded(number, shown_places)
    if rounded == 0:
        # رقم مش ممكن يتكتب في ١٢ خانة: مش صفر، و«صفر» هنا كدبة.
        return DASH
    body = _grouped(rounded, shown_places, grouped=grouped)
    if shown_places > min_places and "." in body:
        # صفر في آخر الخانة بيدّعي دقة مش موجودة: `-1,234.50` بتقول للقرش
        # والقيمة دخلت بعُشر واحد. الأصفار الزايدة بتتشال في الأرقام،
        # والفلوس بس هي اللي بتفضل بخانتين (مسار `kind="money"` فوق).
        # و`min_places` هو اللي بيمنع الشيل لما السطح عايز العمود متساوي.
        body = body.rstrip("0").rstrip(".")
    return to_numerals(_with_sign(body))


#: أقصى خانات عشرية في عمود: نفس سقف القاعدة الموحّدة.
MAX_COLUMN_PLACES: Final[int] = 6

#: أقصى خانات عشرية ممكنة: قيمة محتاجة ٧ خانات (0.0000001) بتاخدها. السقف
#: ``MAX_COLUMN_PLACES`` بيقفل دقة العمود العادي؛ ده بيقفل الصفر الكدّاب.
MAX_EXACT_PLACES: Final[int] = 12


#: خانات كل عملة، للعرض بس. ``omni.values.money`` هو اللي بيملك العملة نفسها
#: (التحويل والتقريب)، والطبقة دي تحت، فمبتستوردش فوق. الاتنين متطابقين
#: ومحروس بتست في ``tests/test_release_blockers_2026_12_12.py``.
CURRENCY_MINOR_UNITS: Final[dict[str, int]] = {
    "EGP": 2,
    "USD": 2,
    "EUR": 2,
    "SAR": 2,
    "AED": 2,
    "QAR": 2,
    "MAD": 2,
    "DZD": 2,
    "YER": 2,
    "SYP": 2,
    "LBP": 2,
    "SDG": 2,
    "JPY": 0,
    "KWD": 3,
    "BHD": 3,
    "OMR": 3,
    "JOD": 3,
    "TND": 3,
    "LYD": 3,
    "IQD": 3,
}

#: طول كود العملة في ISO 4217 («KWD»، «JPY»).
_ISO_CODE_LENGTH: Final[int] = 3


def _with_sign(text: str) -> str:
    """الإشارة السالبة على شمال الرقم في سطر RTL: علامة اتجاه قبلها.

    فرع الفلوس كان بيعمل كده من الأول، والأرقام غير المالية لأ — فالإشارة كانت
    بتتنقل على الناحية التانية بعد `display()` في الـPDF.
    """
    return LRM + text if text.startswith("-") else text


def money_places(unit: str) -> int:
    """خانات العملة من تعريفها: KWD تلاتة، JPY صفر، وغيرها خانتين.

    الوحدة ممكن تكون كود ISO («KWD») أو واحدة من الوحدات المكتوبة («دينار»).
    """
    code = (unit or "").strip().upper()
    if len(code) == _ISO_CODE_LENGTH and code.isalpha():
        return CURRENCY_MINOR_UNITS.get(code, _TWO_DECIMALS)
    return _TWO_DECIMALS


def shown_places(value: Any, *, money: bool = False) -> int:
    """عدد الخانات اللي القاعدة نفسها بتستخدمه للقيمة دي لوحدها.

    مش سقف: ``0.0035`` محتاجة أربع خانات عشان ما تتقريش صفر، و``5.333333``
    بتاخد خانتين لأن الزيادة مش بتفرق أكتر من ١٪. العمود بياخد أوسع واحدة
    فيهم، فكل خاناته بتطلع بنفس الشكل.
    """
    shown = number_text(value, "money" if money else "number", min_places=2)
    _whole, dot, fraction = shown.partition(".")
    if not dot:
        return 0
    digits = ""
    for character in fraction:
        if not character.isdigit():
            break
        digits += character
    return len(digits)


def places_from_widest(widest: int) -> int:
    """خانات عمود من أوسع قيمة فيه، بحد ``MAX_EXACT_PLACES``."""
    return min(max(widest, 0), MAX_EXACT_PLACES)


def column_places(values: Iterable[Any], *, money: bool = False) -> int:
    """خانات العمود كله: صيغة واحدة لكل خاناته.

    عمود فيه ``1,250,000`` جنب ``1,249,875.50`` بيقرو كأنهم رقمين من تقريرين،
    والشاشة بتقول ``1,250,000.00``. الخانات بتتحسب من أوسع قيمة في العمود
    بقاعدة الورق نفسها، فكل خانات العمود بتطلع بنفس الشكل، والعدد الصحيح
    بيفضل عدد.
    """
    widest = 0
    for value in values:
        widest = max(widest, shown_places(value, money=money))
    return places_from_widest(widest)
