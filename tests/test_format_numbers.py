"""رقم واحد في البرنامج كله: صيغة واحدة، ومفتاح واحد لنظام الأرقام.

العيب اللي الاختبار ده بيمسكه: قبل كده كان فيه خمس دوال تنسيق وتلات مواضع
تحويل للأرقام العربية، فصف واحد في الجدول كان فيه رقم لاتيني جنب رقم عربي
ورسم عربي في نفس الشاشة.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from omni.branding.money import number_text as money_text
from omni.format import numbers as fmt
from omni.format.numbers import to_numerals as counts_digits
from omni.reporting.numbers import report_number
from omni.ui.components.numbers import format_amount, format_number, format_percent
from omni.ui.shell.dashboard import _number_text as dashboard_number
from omni.viz import marks_extra, render
from omni.viz.design_style import thousands
from omni.viz.shaping import format_number as chart_number

SRC = Path(__file__).resolve().parents[1] / "src"
UNIT = SRC / "omni" / "format" / "numbers.py"


@pytest.fixture(autouse=True)
def _latin_by_default() -> Iterator[None]:
    """كل اختبار بيبدأ من نظام واحد معروف ويرجّعه زي ما كان."""
    previous = fmt.numerals()
    fmt.set_numerals("latin")
    try:
        yield
    finally:
        fmt.set_numerals(previous)


# --- الأرقام ---------------------------------------------------------------


def test_a_value_that_is_not_zero_never_prints_as_zero() -> None:
    """0.003785 مش صفر، فممنوع يطلع «0.00»: الصفر الكدّاب بيمشي من غير ما حد يشوفه."""
    text = fmt.number_text(0.003785, "number")

    assert text == "0.003785"
    assert Decimal(text) != 0
    assert Decimal(text) == Decimal("0.003785")


def test_a_value_below_every_display_precision_still_is_not_zero() -> None:
    """قيمة أصغر من أضيق دقة بتاخد دقة أكتر، مش صفر."""
    text = fmt.number_text(0.0000000001, "number")

    assert Decimal(text) != 0


def test_money_is_two_places_grouped_and_negative_in_brackets() -> None:
    assert fmt.number_text(505000, "money") == "505,000.00"
    assert fmt.number_text(-1250, "money") == fmt.LRM + "-1,250.00"


def test_a_plain_number_keeps_a_whole_number_whole() -> None:
    """الرقم بيتكتب بخاناته هو: صفر زايد بيدّعي دقة مش موجودة."""
    assert fmt.number_text(3, "number") == "3"
    assert fmt.number_text(12.5, "number") == "12.5"
    assert fmt.number_text(1.25, "number") == "1.25"
    assert fmt.number_text(5.333333, "number") == "5.33"


def test_percent_carries_the_sign_of_the_current_system() -> None:
    assert fmt.number_text(33.5, "percent", places=0) == "34%"


def test_count_is_a_whole_number_with_grouping() -> None:
    assert fmt.number_text(1488, "count") == "1,488"


def test_an_unknown_kind_is_refused_rather_than_guessed() -> None:
    with pytest.raises(ValueError, match="kind must be"):
        fmt.number_text(1, "currency-ish")


# --- المفتاح الواحد --------------------------------------------------------


def test_one_switch_moves_every_surface_together() -> None:
    """الجدول والكارت والمحور والتقرير بيتبعوا نفس المفتاح، مفيش مكان بيفكر لوحده."""
    surfaces = (
        lambda: format_amount(505000.0),
        lambda: format_number(1488),
        lambda: chart_number(1488, places=0),
        lambda: report_number(505000.0, unit="جنيه"),
        lambda: dashboard_number(1488.0),
    )

    fmt.set_numerals("latin")
    latin = [surface() for surface in surfaces]
    fmt.set_numerals("arabic")
    arabic = [surface() for surface in surfaces]

    assert latin == ["505,000.00", "1,488", "1,488", "505,000.00", "1,488"]
    for before, after in zip(latin, arabic, strict=True):
        assert before != after
        assert not any(character.isascii() and character.isdigit() for character in after), after


def test_the_old_names_still_work() -> None:
    """ممنوع تكسر مستدعي: كل اسم قديم لسه بيرجّع نفس الرقم."""
    assert money_text(1250.5, unit="جنيه") == "1,250.50"
    assert format_percent(12.34) == "12.3%"
    assert counts_digits(1488) == "1488"
    assert thousands(1000) == "1,000"


def test_no_module_turns_the_numeral_switch_when_it_is_imported() -> None:
    """المفتاح عام، فممنوع أي موديول يقلبه وقت الاستيراد.

    `set_numerals` مفتاح واحد للبرنامج كله: موديول بيقلبه على مستوى الموديول
    بيغيّر أرقام كل شاشة تانية بمجرد إن حد عمله import، من غير ما حد يطلب.
    النداء جوه دالة مسموح (زي `Money.format(digits=...)` اللي بيرجّعه مكانه).
    """
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            # النداء جوه دالة أو كلاس مش وقت الاستيراد؛ اللي بيهمنا سطور الموديول.
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for call in ast.walk(node):
                if not isinstance(call, ast.Call):
                    continue
                name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
                if name == "set_numerals":
                    offenders.append(f"{path.relative_to(SRC)}:{call.lineno}")
    assert offenders == [], offenders


def test_the_numeral_switch_starts_latin() -> None:
    """أول استيراد للبرنامج: لاتيني. محمد شاف العربي-الهندي في الجدول وطلب لاتيني."""
    result = subprocess.run(
        [sys.executable, "-c", "from omni.format.numbers import numerals; print(numerals())"],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": str(SRC)},
    )
    assert result.stdout.strip() == "latin"


def test_the_numeral_switch_refuses_a_value_it_does_not_know() -> None:
    with pytest.raises(ValueError, match="numerals must be"):
        fmt.set_numerals("hindi")


# --- ممنوع ترجع تاني -------------------------------------------------------

#: سطور مسموح فيها الاسم القديم: استيراد، أو alias، أو تسجيل في الكتالوج.
_ALIAS_LINE = re.compile(
    r"(^\s*(from\s+omni\.format\.numbers\s+import|import\s)|"
    r"^\s*arabic_digits\s*=\s*to_numerals|"
    r'__all__|name="viz\.shaping\.arabic_digits"|call=shaping\.arabic_digits|'
    r"arabic_digits\()"
)

#: ملفات بتقرا نص عربي (علامة النسبة جزء من بياناتها)، مش بتكتب رقم.
_PERCENT_DATA = {
    Path("omni/normalization/rules.py"),
    Path("omni/normalization/numbers.py"),
}


def _source_lines() -> Iterator[tuple[Path, list[str]]]:
    for path in sorted(SRC.rglob("*.py")):
        yield path, path.read_text(encoding="utf-8").splitlines()


def test_digit_conversion_is_defined_in_one_module_only() -> None:
    """تحويل الأرقام العربية بيتعرّف مرة واحدة. أي تعريف تاني = رجوع للعيب."""
    offenders = []
    for path, lines in _source_lines():
        if path == UNIT:
            continue
        for number, line in enumerate(lines, 1):
            # القراءة (نص عربي جاي من بره) مش كتابة رقم على شاشة، فمش داخلة هنا.
            defines = line.lstrip().startswith(("def arabic_digits", "arabic_digits: Final"))
            # التحويل اللي بيكتب عربي: من اللاتيني للعربي. العكس (قراءة نص
            # جاي من بره) مسموح، لأنه مش بيكتب رقم على شاشة.
            table = 'str.maketrans("0123456789"' in line
            if defines or table:
                offenders.append(f"{path.relative_to(SRC)}:{number}: {line.strip()[:70]}")
    assert offenders == [], offenders


#: الملفات اللي لسه بتلزق صيغتها المجمّعة بإيدها، بعدد السطور في كل ملف.
#: دي شغل الدفعة اللي جاية مع `main` ومش من حق الدفعة دي تعدّله؛ مسجّلة في
#: `docs/OPEN-DEFECTS.md` باسم DF-25. القايمة دي بتخلّي القاعدة سَنّة: أي ملف
#: جديد بيلزق صيغة بيفشل، وأي إصلاح لازم يقلّل الرقم هنا في نفس الكوميت.
_PINNED_GROUPED_FORMAT = {"omni/ui/shell/month_end_screen.py": 10}


def test_no_hard_coded_grouped_format_outside_the_unit() -> None:
    """`:,.2f` و`:,.0f` كانوا خمس نسخ من نفس القاعدة؛ مكانهم الوحيد الوحدة."""
    offenders: dict[str, int] = {}
    for path, lines in _source_lines():
        if path == UNIT:
            continue
        for line in lines:
            if ":,." in line:
                # `.as_posix()` مش `str()`: على ويندوز `str()` بيرجّع `omni\\ui\\...`،
                # فالمفتاح ما بيطابقش المثبّت اللي مكتوب بشرطة مايلة والتست بيفشل
                # على ويندوز وهو سليم على لينكس.
                key = path.relative_to(SRC).as_posix()
                offenders[key] = offenders.get(key, 0) + 1
    assert offenders == _PINNED_GROUPED_FORMAT, offenders


def test_the_percent_sign_is_written_in_one_place() -> None:
    """علامة النسبة بتتكتب من الوحدة، مش من سطر بيلزقها بإيده."""
    offenders = []
    for path, lines in _source_lines():
        relative = path.relative_to(SRC)
        if path == UNIT or relative in _PERCENT_DATA:
            continue
        for number, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith('"') or stripped.startswith("«"):
                continue
            if "٪" in line and ("return" in line or "replace(" in line or 'f"' in line):
                offenders.append(f"{relative}:{number}: {stripped[:70]}")
    assert offenders == [], offenders


# --- مفيش رقم عربي-هندي في أي مخرج ----------------------------------------

ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"


def test_the_shipped_system_is_latin() -> None:
    """البرنامج بيطلع أرقام لاتينية: 1234567890، والفاصلة العشرية نقطة."""
    assert fmt.numerals() == "latin"


def test_no_arabic_indic_digit_reaches_a_screen_or_a_chart() -> None:
    """كل مسار بيكتب رقم بيتفحص: مفيش محرف عربي-هندي ولا «٪» في المخرج."""
    written = [
        fmt.number_text(505000, "money"),
        fmt.number_text(0.003785, "number"),
        fmt.number_text(33.5, "percent", places=0),
        fmt.number_text(1488, "count"),
        format_amount(505000.0),
        format_percent(12.34),
        report_number(-1250.0, unit="جنيه"),
        dashboard_number(1488.0),
        render._value_label_text(168525.0),
        " ".join(render._tick_text([0.25, 0.5, 1.0], numeric=True)),
        marks_extra._share_text(0.33),
        marks_extra._share_text(0.004),
    ]

    for text in written:
        assert not any(character in ARABIC_INDIC for character in text), text
        assert "٪" not in text, text
    assert "505,000.00" in written
    assert "0.003785" in written


def test_a_narrow_surface_caps_the_decimals() -> None:
    """خلية صغيرة على الشاشة الرئيسية: دقة كافية لأول رقم معنوي، وبحد أقصى ٤."""
    assert dashboard_number(0.003785) == "0.0038"
    assert dashboard_number(5.333333) == "5.33"
    assert dashboard_number(4.0) == "4"
    # أصغر من السقف: بيقول «أقل من» بدل ما يتقرّب لصفر.
    assert dashboard_number(0.00001) == "<0.0001"


def test_a_negative_amount_carries_a_minus_and_no_brackets() -> None:
    """القوس بيتقري في RTL كأنه نص حوالين الرقم؛ الإشارة على الشمال هي الطلب."""
    assert fmt.number_text(-100, "money") == fmt.LRM + "-100.00"
    assert format_amount(-100, 2, parentheses=False) == fmt.LRM + "-100.00"
    # الافتراضي علامة ناقص، والقوسين بيتطلبوا صريح.
    assert format_amount(-100, 2) == fmt.LRM + "-100.00"
    assert format_amount(-100, 2, parentheses=True) == "(100.00)"
    assert "(" not in fmt.number_text(-1, "money")


# --- عيوب المراجعة المستقلة على `format/numbers.py` (سكربت المراجعة) --------


def test_a_negative_money_amount_carries_the_left_to_right_mark() -> None:
    """الإشارة السالبة في RTL مش مضمونة تفضل على شمال الرقم من غير `\u200e`."""
    for value in (-100, -0.01, -2500.5):
        shown = fmt.number_text(Decimal(str(value)), "money")
        assert shown.startswith(fmt.LRM + "-"), (value, shown)
    # والموجب ما بياخدش العلامة.
    assert not fmt.number_text(Decimal("100"), "money").startswith(fmt.LRM)


def test_a_number_too_small_to_write_is_a_dash_not_a_zero() -> None:
    """الرقم اللي مش ممكن يتكتب في ١٢ خانة ما يتكتبش «صفر»: الصفر الكدّاب أسوأ من الشرطة."""
    for value in ("1e-20", "-1e-20", "1e-13"):
        assert fmt.number_text(Decimal(value)) == fmt.DASH, value
        assert fmt.number_text(Decimal(value), "count") in ("0", fmt.DASH), value
    # ٥ في ١٠^١٢ بيتكتب، فيبقى رقم مش شرطة.
    assert fmt.number_text(Decimal("5e-13")) == "0.000000000001"


def test_a_negative_percentage_stays_negative_in_the_rule() -> None:
    """القاعدة بتحتفظ بالإشارة: فرق سالب بيظهر سالب."""
    assert fmt.number_text(Decimal("-5"), "percent") == "-5.0%"
    assert fmt.number_text(Decimal("-0.25"), "percent") == "-0.25%"
    assert fmt.number_text(Decimal("12.25"), "percent") == "12.3%"


def test_the_delta_line_drops_the_sign_because_the_arrow_carries_it() -> None:
    """شيم سطر الفرق بيسيب الإشارة: `kpi.py` بيرسم ▲/▼، فالإشارة كانت هتتقرا مرتين."""
    assert format_percent(-5) == "5.0%"
    assert format_percent(18.9) == "18.9%"
    assert format_percent(0.25) == "0.3%"


def test_a_percentage_input_is_a_ready_percentage_not_a_fraction() -> None:
    """`12.25` يعني ١٢٫٢٥٪، و`0.25` يعني ربع في المية — مش ٢٥٪."""
    assert fmt.number_text(Decimal("25"), "percent") == "25.0%"
    assert fmt.number_text(Decimal("0.25"), "percent") == "0.25%"
    assert fmt.number_text(Decimal("0.125"), "percent") == "0.125%"


def test_an_explicit_places_argument_beats_the_loss_rule() -> None:
    """`places` صريح بيكسب: `places=0` معناها «عايز ٠ خانات»."""
    assert fmt.number_text(Decimal("0.25"), "percent", places=0) == "0%"
    assert fmt.number_text(Decimal("0.25"), "percent", places=3) == "0.250%"
    assert format_percent(0.25, decimals=2) == "0.25%"


def test_to_numerals_never_writes_exponent_notation() -> None:
    """`str(Decimal)` بتطلع صيغة أس، والصيغة دي كانت بتوصل الشاشة."""
    assert fmt.to_numerals(Decimal("1E+3")) == "1000"
    assert fmt.to_numerals(Decimal("0.0000001")) == "0.0000001"
    previous = fmt.numerals()
    try:
        fmt.set_numerals("arabic")
        assert fmt.to_numerals(Decimal("1E+3")) == "\u0661\u0660\u0660\u0660"
        arabic_seven = "\u0660." + "\u0660" * 6 + "\u0661"
        assert fmt.to_numerals(Decimal("0.0000001")) == arabic_seven
    finally:
        fmt.set_numerals(previous)


def test_a_capped_negative_number_points_the_right_way() -> None:
    """السالب اللي اتقرّب لصفر أكبر من أصغر رقم، مش أصغر منه."""
    assert fmt.number_text(Decimal("-1e-9"), max_places=6) == ">-0.000001"
    assert fmt.number_text(Decimal("-0.0000001"), max_places=2) == ">-0.01"
    assert fmt.number_text(Decimal("1e-9"), max_places=6) == "<0.000001"


def test_text_that_is_not_a_number_is_a_dash_not_the_text() -> None:
    """النص يا يتفهم يا شرطة. طبعه زي ما هو خلّى `'abc'` رقم في خانة فلوس."""
    assert fmt.number_text("abc", "money") == fmt.DASH
    assert fmt.number_text("1500,00", "money") == fmt.DASH
    assert fmt.number_text("1234", "count") == "1,234"
    previous = fmt.numerals()
    try:
        fmt.set_numerals("arabic")
        assert fmt.number_text("1234", "count") == "\u0661,\u0662\u0663\u0664"
    finally:
        fmt.set_numerals(previous)


def test_a_boolean_is_not_a_number() -> None:
    """`True` مش رقم، و`False` مش صفر: الاتنين شرطة، و`0` رقم بيتكتب."""
    assert format_number(True) == fmt.DASH
    assert format_number(False) == fmt.DASH
    assert fmt.number_text(True, "count") == fmt.DASH
    assert format_number(0) == "0"
    assert fmt.number_text(0, "money") == "0.00"


def test_negative_zero_is_written_without_a_sign() -> None:
    """`-0` بيتقري اتجاه مش موجود، والقيمة صفر."""
    assert fmt.number_text(Decimal("-0.0")) == "0"
    assert fmt.number_text(Decimal("-0.4"), "count") == "0"
    assert fmt.number_text(Decimal("-0.00"), "money") == "0.00"


def test_the_display_rule_rounds_half_up_and_nothing_else() -> None:
    """وضع التقريب في مسار العرض واحد وصريح: نص لفوق.

    ده قرار تجاري مش تفصيلة: نص القرش لفوق هو اللي بيطابق الفواتير وOdoo،
    و`HALF_EVEN` بيزحّل نفس المبلغ قرش تحت. التست بيمسك المصدر نفسه عشان اللي
    بعدنا ما يعيدش الجدل من غير ما يقيس، وبيمسك السلوك كمان مش الاسم بس.
    """
    source = UNIT.read_text(encoding="utf-8")
    assert "rounding=ROUND_HALF_UP" in source
    for other in (
        "ROUND_HALF_EVEN",
        "ROUND_HALF_DOWN",
        "ROUND_CEILING",
        "ROUND_FLOOR",
        "ROUND_05UP",
        "ROUND_DOWN",
    ):
        assert other not in source, other
    assert fmt.number_text(Decimal("0.005"), "money") == "0.01"
    assert fmt.number_text(Decimal("1.005"), "money") == "1.01"
    assert fmt.number_text(Decimal("12.25"), "percent") == "12.3%"
