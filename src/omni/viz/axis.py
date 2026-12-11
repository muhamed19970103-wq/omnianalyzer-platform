"""The value-axis ladder, shared by every chart the product draws.

The dashboard draws its bars itself and the exported report draws them through
matplotlib, but both have to label the value axis the same way: one series must
read the same in the app and on the page.

The step is always 1, 1.5, 2, 2.5 or 5 times a power of ten, and the top of the
axis is chosen from the step rather than the step from the top. A step of 110,
which gives 0/110/220/330/440, is readable by a machine and not by an
accountant.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

#: الخطوات المسموحة: مضاعفات ١ أو ١٫٥ أو ٢ أو ٢٫٥ أو ٥ من قوة العشرة.
ROUND_FACTORS: tuple[float, ...] = (1.0, 1.5, 2.0, 2.5, 5.0)

#: عدد الفواصل اللي المحور بيختار منها: من تلاتة لخمسة، يعني ٤–٦ علامات.
INTERVAL_CHOICES: tuple[int, ...] = (3, 4, 5)

#: محور بياناتها كلها صفر: خطوة ثابتة بدل أربع علامات فوق بعض.
FLAT_TICKS: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0)

#: أقصى قوة عشرة بندور فيها؛ الخطوة فوق كده مالهاش معنى على شاشة.
MAX_MAGNITUDE: float = 1e12


def round_step(raw: float, *, integral: bool = False) -> float:
    """The smallest round step at or above `raw`, from the allowed ladder."""
    if raw <= 0:
        return 1.0
    magnitude = float(10.0 ** math.floor(math.log10(raw)))
    while magnitude < MAX_MAGNITUDE:
        for factor in ROUND_FACTORS:
            step = factor * magnitude
            # سلسلة كلها أعداد صحيحة ما بتاخدش خطوة بكسر: محور ٧ مستندات ما يقولش ١٫٥.
            if integral and not float(step).is_integer():
                continue
            if raw <= step + 1e-12:
                return step
        magnitude *= 10.0
    return 10.0 * magnitude


def _signed_ticks(low: float, high: float, *, integral: bool) -> list[float]:
    """سلم واحد حوالين الصفر لسلسلة فيها سالب: نفس الخطوة فوق وتحت.

    خطوة مختلفة على كل ناحية بتخلي المسافة بين ٠ و٢٠٠٠ غير المسافة بين ٠
    و-٢٠٠٠، والقارئ بيقارن الخسارة بالربح بالطول. الصفر علامة دايمًا.
    """
    span = high - low
    best: tuple[tuple[float, float, int], list[float]] | None = None
    for intervals in INTERVAL_CHOICES:
        step = round_step(span / intervals, integral=integral)
        down = max(0, math.ceil(-low / step - 1e-12))
        up = max(0, math.ceil(high / step - 1e-12))
        ticks = [round(step * (index - down), 6) for index in range(down + up + 1)]
        if 0.0 not in ticks:
            continue
        # أقل فراغ فوق أعلى قيمة، ثم أقل فراغ تحت أوطاها، ثم خطوط أقل.
        key = (
            round(ticks[-1] - high, 6),
            round(ticks[0] - low, 6),
            down + up,
        )
        if best is None or key < best[0]:
            best = (key, ticks)
    return best[1] if best is not None else [round(low, 6), 0.0, round(high, 6)]


def axis_ticks(values: Sequence[float]) -> list[float]:
    """Tick values whose every label is a round multiple of a round step.

    The tick count may be anything from four to six lines, and the choice is the
    one that leaves the least empty plot above the tallest value while keeping
    the labels readable. A series of whole numbers gets whole-number ticks.

    A series with a loss gets a ladder that reaches it: the axis runs from the
    lowest value to the highest with one step on both sides of zero. Before
    that, ``axis_ticks([-50000, -20000, -100])`` returned ``0 … 1``, and the
    dashboard drew those bars from a scale that had nothing to do with them.
    """
    if not values:
        return []
    low = min(values)
    high = max(values)
    if low == 0 and high == 0:
        # كل الفئات صفر: محور حقيقي، مش أربع خطوط فوق بعض.
        return list(FLAT_TICKS)
    integral = all(float(value).is_integer() for value in values)
    if low < 0:
        return _signed_ticks(low, high, integral=integral)
    tallest = high
    best: tuple[tuple[float, int], list[float]] | None = None
    for intervals in INTERVAL_CHOICES:
        step = round_step(tallest / intervals, integral=integral)
        ticks = [round(step * index, 6) for index in range(intervals + 1)]
        headroom = ticks[-1] - tallest
        # Least empty space above the bars; on a tie, the axis with more lines.
        key = (headroom, -intervals)
        if best is None or key < best[0]:
            best = (key, ticks)
    return best[1]


__all__ = [
    "FLAT_TICKS",
    "INTERVAL_CHOICES",
    "ROUND_FACTORS",
    "axis_ticks",
    "round_step",
]
