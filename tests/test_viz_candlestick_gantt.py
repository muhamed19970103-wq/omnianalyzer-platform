"""شمعة وجانت: الماركين اللي المحرك بيرسمهم ومفيش اختبار كان بيمسك شكلهم.

الاختبار بيمسك الرسم نفسه (عدد الأشكال اللي اترسمت ولونها وعرضها)، مش بس إن
النداء ما رفعش استثناء.
"""

from __future__ import annotations

import matplotlib
import pandas as pd
import pytest
from matplotlib.figure import Figure
from tests.factories import FAKE_SHA, chart_spec

from omni.viz.models import Channel, DataRef, FieldRef, MarkType
from omni.viz.render import _draw_candlestick, _draw_gantt

matplotlib.use("Agg")

UP = "#009E73"
DOWN = "#D55E00"


def _field(name: str, dtype: str = "number") -> FieldRef:
    return FieldRef(field=name, dtype=dtype)


def _data(columns: list[str], rows: int) -> DataRef:
    return DataRef(
        dataset_id="dataset:candles", dataset_hash=FAKE_SHA, row_count=rows, columns=columns
    )


def test_a_candlestick_draws_one_body_and_one_wick_per_period() -> None:
    """كل فترة ليها جسم وعمود واحد، ولون الجسم بيقول طلعت ولا نزلت."""
    rows = [
        {"period": "الأسبوع ١", "ohlc": (10.0, 14.0, 9.0, 13.0)},  # طلعت
        {"period": "الأسبوع ٢", "ohlc": (13.0, 15.0, 8.0, 9.0)},  # نزلت
        {"period": "الأسبوع ٣", "ohlc": (9.0, 12.0, 7.0, 11.0)},  # طلعت
        {"period": "الأسبوع ٤", "ohlc": (11.0, 13.0, 6.0, 7.0)},  # نزلت
    ]
    frame = pd.DataFrame(rows)
    spec = chart_spec(
        mark=MarkType.CANDLESTICK,
        encoding={
            Channel.X: _field("period", "text"),
            Channel.Y: _field("ohlc"),
            Channel.DETAIL: _field("period", "text"),
        },
        data=_data(["period", "ohlc"], len(rows)),
    )
    axes = Figure().add_subplot(111)
    assert _draw_candlestick(axes, frame, spec) == len(rows)
    bodies = [matplotlib.colors.to_hex(patch.get_facecolor()) for patch in axes.patches]
    assert len(bodies) == len(rows)
    assert sum(1 for colour in bodies if colour == UP.lower()) == 2
    assert sum(1 for colour in bodies if colour == DOWN.lower()) == 2


def test_a_candlestick_without_the_four_prices_is_refused_by_name() -> None:
    """عمود مش فيه أربع أسعار بيترفض برسالة، مش بيرسم شمعة غلط."""
    frame = pd.DataFrame([{"period": "أ", "ohlc": (10.0, 14.0)}])
    spec = chart_spec(
        mark=MarkType.CANDLESTICK,
        encoding={
            Channel.X: _field("period", "text"),
            Channel.Y: _field("ohlc"),
            Channel.DETAIL: _field("period", "text"),
        },
        data=_data(["period", "ohlc"], 1),
    )
    with pytest.raises(Exception, match="four columns"):
        _draw_candlestick(Figure().add_subplot(111), frame, spec)


def test_a_gantt_draws_one_span_per_task_with_its_own_duration() -> None:
    """كل مهمة شريط واحد، وعرضه هو مدتها."""
    rows = [
        {"start": 0.0, "days": 3.0},
        {"start": 2.0, "days": 5.0},
        {"start": 4.0, "days": 2.0},
        {"start": 7.0, "days": 4.0},
    ]
    frame = pd.DataFrame(rows)
    spec = chart_spec(
        mark=MarkType.GANTT,
        encoding={Channel.X: _field("start"), Channel.Y: _field("days")},
        data=_data(["start", "days"], len(rows)),
    )
    axes = Figure().add_subplot(111)
    assert _draw_gantt(axes, frame, spec) == len(rows)
    widths = [round(patch.get_width(), 3) for patch in axes.patches]
    assert widths == [row["days"] for row in rows]
    lefts = [round(patch.get_x(), 3) for patch in axes.patches]
    assert lefts == [row["start"] for row in rows]
