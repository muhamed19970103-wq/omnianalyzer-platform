"""محور القيم: خطوات مستديرة، وسقف بيتختار من الخطوة."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest

from omni.viz.axis import FLAT_TICKS, INTERVAL_CHOICES, ROUND_FACTORS, axis_ticks, round_step


def _mantissa(step: float) -> float:
    """The part of a step that is not the power of ten, so it can be checked."""
    return step / 10 ** math.floor(math.log10(step))


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([410.0], [0.0, 150.0, 300.0, 450.0]),
        ([300.0], [0.0, 100.0, 200.0, 300.0]),
        ([885.0], [0.0, 200.0, 400.0, 600.0, 800.0, 1000.0]),
        ([1234.0], [0.0, 250.0, 500.0, 750.0, 1000.0, 1250.0]),
        ([97.0], [0.0, 20.0, 40.0, 60.0, 80.0, 100.0]),
        ([7.0], [0.0, 2.0, 4.0, 6.0, 8.0]),
        ([1.0], [0.0, 1.0, 2.0, 3.0]),
    ],
)
def test_the_axis_lands_on_round_numbers(values: list[float], expected: list[float]) -> None:
    """الأرقام اللي المحاسب بيقراها: ٠/١٥٠/٣٠٠/٤٥٠ مش ٠/١١٠/٢٢٠/٣٣٠."""
    assert axis_ticks(values) == expected


def test_a_series_of_whole_numbers_gets_whole_number_ticks() -> None:
    """سلسلة كلها أعداد صحيحة ما بيطلعش على محورها كسر زي ١٫٥."""
    for tallest in range(1, 60):
        ticks = axis_ticks([float(tallest)])
        assert all(float(tick).is_integer() for tick in ticks), (tallest, ticks)


def test_every_label_is_a_round_multiple_of_the_step() -> None:
    """كل علامة مضاعف صحيح للخطوة، والخطوة نفسها من السلم المسموح."""
    for tallest in (1.0, 7.0, 97.0, 300.0, 410.0, 885.0, 1234.0, 12_345.0, 1_000_000.0):
        ticks = axis_ticks([tallest])
        assert ticks[0] == 0.0
        assert ticks[-1] >= tallest
        assert len(INTERVAL_CHOICES) >= 1
        step = ticks[1]
        for tick in ticks:
            assert abs(tick / step - round(tick / step)) < 1e-9, (tallest, ticks)
        assert any(abs(_mantissa(step) - factor) < 1e-9 for factor in ROUND_FACTORS), (
            tallest,
            step,
        )
        assert 4 <= len(ticks) <= 6, (tallest, ticks)
        # السقف مش سايب نص الرسم فاضي فوق الأطول. الـ٢ الزيادة عشان محور
        # الأعداد الصحيحة ما يقدرش يقرب من ١ أو ٢ بأقل من وحدة كاملة.
        assert ticks[-1] <= tallest * 1.35 + 2, (tallest, ticks)


def test_a_series_that_is_all_zero_still_gets_a_real_axis() -> None:
    """شهر مفيهوش فواتير: محور من صفر لواحد، مش أربع خطوط فوق بعض."""
    assert axis_ticks([0.0, 0.0, 0.0]) == list(FLAT_TICKS)
    assert len(set(FLAT_TICKS)) == len(FLAT_TICKS)


def test_an_empty_series_has_no_axis() -> None:
    """مفيش بيانات مفيش محور."""
    assert axis_ticks([]) == []


def test_the_step_only_grows() -> None:
    """كل ما الأطول يكبر، الخطوة ما بتصغرش."""
    previous = 0.0
    for tallest in (1.0, 2.0, 5.0, 10.0, 25.0, 100.0, 410.0, 1000.0, 5000.0):
        step = round_step(tallest / 4)
        assert step >= previous
        previous = step


def test_a_loss_series_gets_an_axis_that_reaches_the_loss() -> None:
    """سلسلة خسائر: المحور بيغطي أوطى قيمة وفيه الصفر، مش ٠…١ (P1-46)."""
    values = [-50000.0, -20000.0, -100.0]
    ticks = axis_ticks(values)
    assert ticks != list(FLAT_TICKS)
    assert ticks[0] <= min(values)
    assert ticks[-1] >= 0.0
    assert 0.0 in ticks
    steps = [round(second - first, 6) for first, second in pairwise(ticks)]
    assert len(set(steps)) == 1, ticks


def test_a_mixed_series_keeps_zero_inside_the_axis() -> None:
    """ربح وخسارة مع بعض: الصفر جوّه المحور، والخطوة واحدة على الناحيتين."""
    values = [-50000.0, 30000.0, -100.0]
    ticks = axis_ticks(values)
    assert ticks[0] <= min(values)
    assert ticks[-1] >= max(values)
    assert 0.0 in ticks
    steps = [round(second - first, 6) for first, second in pairwise(ticks)]
    assert len(set(steps)) == 1, ticks
