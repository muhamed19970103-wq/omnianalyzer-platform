"""The indicator strip: computed numbers in, a dash for anything not computed."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from omni.ui.components import (
    Kpi,
    KpiCard,
    KpiStrip,
    Sparkline,
    design,
)
from omni.ui.components.numbers import DASH


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module, offscreen and right to left."""
    existing = QApplication.instance()
    application = existing if isinstance(existing, QApplication) else QApplication([])
    application.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    return application


def test_the_strip_is_the_design_height_and_one_card_per_measure() -> None:
    strip = KpiStrip([Kpi("أ", 1), Kpi("ب", 2), Kpi("ج", 3)], "light")
    assert strip.height() == design.metric("kpi_strip_h")
    assert len(strip.cards) == 3
    assert [card.value_text for card in strip.cards] == ["1", "2", "3"]
    assert strip.card(1).height() == design.metric("kpi_card_h")


def test_a_computed_number_is_grouped_and_a_missing_one_is_a_dash() -> None:
    card = KpiCard("القيود المرحّلة", 18742, 3.1)
    assert card.value_text == "18,742"
    assert card.is_empty is False
    card.set_value(None)
    assert card.value_text == DASH
    assert card.is_empty is True


def test_a_float_takes_the_program_number_format_and_a_whole_float_loses_it() -> None:
    """القاعدة الوحيدة (`omni.format.numbers`): الرقم بخاناته هو، بلا أصفار زايدة."""
    assert KpiCard("س", 4.8).value_text == "4.8"
    assert KpiCard("س", 4.0).value_text == "4"


def test_a_money_card_keeps_two_decimals() -> None:
    """بطاقة بتعرض مبلغ بتفضل بخانتين، زي عمود المبلغ في الجدول."""
    assert KpiCard("إجمالي المبيعات", 125000).value_text == "125,000.00"
    assert KpiCard("إجمالي المبيعات", 125000.5).value_text == "125,000.50"
    assert KpiCard("القيود المرحّلة", 125000).value_text == "125,000"


def test_the_delta_says_which_way_and_is_painted_for_it() -> None:
    rising = KpiCard("أ", 10, 3.1)
    assert rising.delta_text == "\u25b2 3.1%"
    assert rising.direction == "up"
    assert rising.tone == "success"
    falling = KpiCard("ب", 10, -18.9)
    assert falling.delta_text == "\u25bc 18.9%"
    assert falling.direction == "down"
    assert falling.tone == "danger"
    flat = KpiCard("ج", 10, 0)
    assert flat.direction == "flat"
    assert flat.tone == "neutral"


def test_a_tone_of_its_own_overrides_the_sign() -> None:
    card = KpiCard("حسابات غير مطابقة", 2, 18.9, (), "warning")
    assert card.direction == "up"
    assert card.tone == "warning"


def test_a_delta_nobody_computed_is_a_dash() -> None:
    card = KpiCard("س", 10)
    assert card.delta_text == DASH
    assert card.direction == "flat"


def test_an_unknown_tone_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown tone"):
        KpiCard("س", 1, 2.0, (), "purple")


def test_setting_a_value_again_keeps_the_same_card() -> None:
    card = KpiCard("س", 1, 1.0)
    card.set_value(2481903, 12.6)
    assert card.value_text == "2,481,903"
    assert card.delta_text == "\u25b2 12.6%"


def test_the_thumbnail_line_follows_its_series() -> None:
    spark = Sparkline((1.0, 2.0, 3.0, 2.0), "success")
    spark.resize(120, 40)
    points = spark.points()
    assert len(points) == 4
    assert [point.x() for point in points] == sorted(point.x() for point in points)
    assert min(point.y() for point in points) == 0.0
    assert max(point.y() for point in points) == 40.0
    spark.set_series((5.0, 6.0))
    assert spark.series == (5.0, 6.0)
    assert len(spark.points()) == 2


def test_one_value_is_not_a_line() -> None:
    spark = Sparkline((3.0,), "success")
    spark.resize(100, 30)
    assert spark.points() == []


def test_the_strip_repaints_in_the_other_mode() -> None:
    strip = KpiStrip([Kpi("س", 1, 1.0)], "light")
    assert strip.mode == "light"
    strip.set_theme("dark")
    assert strip.mode == "dark"
    assert strip.card(0).mode == "dark"
    assert design.colour("bg_surface", "dark") in strip.card(0).styleSheet()
    assert design.colour("bg_surface", "light") not in strip.card(0).styleSheet()


def test_the_strip_swaps_its_cards() -> None:
    strip = KpiStrip([Kpi("س", 1)], "light")
    strip.set_cards([Kpi("ص", 2), Kpi("ع", 3)])
    assert [card.value_text for card in strip.cards] == ["2", "3"]
