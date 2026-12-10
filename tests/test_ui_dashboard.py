"""The dashboard screen: numbers from one query, and a bar the reader can press."""

from __future__ import annotations

import math
import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel
from omni.ui.shell.dashboard import DashboardScreen


def model() -> DuckTableModel:
    """Three cities, two of them repeated, so a grouping has something to add up."""
    frame = pd.DataFrame(
        {
            "city": ["القاهرة", "القاهرة", "الجيزة", "الإسكندرية"],
            "kind": ["مبيعات", "مشتريات", "مبيعات", "مبيعات"],
            "amount": [100.0, 50.0, 300.0, 25.0],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture
def screen():
    """A dashboard over the fixture table, shown so it can be pressed."""
    board = DashboardScreen(model())
    board.resize(900, 520)
    board.show()
    QApplication.instance().processEvents()
    yield board
    board.close()


def test_the_cards_are_the_database_s_own_numbers(screen) -> None:
    """Total, row count and average come from one query, not from the bars."""
    assert screen.totals() == {"total": 475.0, "rows": 4.0, "average": 118.75}
    assert [card.value.text() for card in screen.cards] == ["475.00", "4", "118.75"]


def test_the_bars_group_the_measure_biggest_first(screen) -> None:
    """One bar per category, the largest first, and no more than the cap."""
    assert screen.series() == [("الجيزة", 300.0), ("القاهرة", 150.0), ("الإسكندرية", 25.0)]
    assert len(screen.chart.series()) == 3


def test_a_press_on_a_bar_narrows_the_whole_screen(screen) -> None:
    """The press is a real click on the widget, not a call to a method."""
    chart = screen.chart
    # The second bar is القاهرة; the press lands where that bar is drawn.
    point = chart.bar_rect(1).center()
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=point)
    assert screen.active_filters() == {"city": "القاهرة"}
    assert [card.value.text() for card in screen.cards] == ["150.00", "2", "75.00"]
    assert len(screen.chips()) == 1


def test_a_chip_takes_its_filter_back(screen) -> None:
    """The chip names the filter and clears it when pressed."""
    screen.filter_by("city", "القاهرة")
    chip = screen.chips()[0]
    assert "القاهرة" in chip.text()
    chip.click()
    assert screen.active_filters() == {}
    assert [card.value.text() for card in screen.cards] == ["475.00", "4", "118.75"]


def test_a_date_dimension_is_read_in_time_order() -> None:
    """عمود تاريخ بيتقري بالزمن، مش بالطول: الترتيب بالمبلغ بيبعتر الشهور."""
    frame = pd.DataFrame(
        {
            "day": ["2026-03-19", "2026-01-12", "2026-02-03"],
            "amount": [2200.0, 12500.0, 3150.0],
        }
    )
    frame["day"] = pd.to_datetime(frame["day"]).dt.date
    connection = duckdb.connect()
    connection.register("src", frame)
    board = DashboardScreen(model=DuckTableModel(connection, "src"))
    board.show()
    QApplication.instance().processEvents()
    try:
        board.dimension_box.setCurrentText("day")
        board.measure_box.setCurrentText("amount")
        assert [label for label, _value in board.series()] == [
            "2026-01-12",
            "2026-02-03",
            "2026-03-19",
        ]
    finally:
        board.close()


def test_another_grouping_redraws_the_bars(screen) -> None:
    """Choosing a different column changes the grouping, not just the title."""
    assert screen.dimension_box.count() >= 2
    screen.dimension_box.setCurrentText("kind")
    assert [label for label, _value in screen.series()] == ["مبيعات", "مشتريات"]
    assert screen.series()[0] == ("مبيعات", 425.0)


def test_another_operation_redraws_the_cards(screen) -> None:
    """Count and average are real aggregates over the same rows."""
    screen.aggregation_box.setCurrentIndex(screen.aggregation_box.findData("count"))
    assert screen.totals()["total"] == 4.0
    screen.aggregation_box.setCurrentIndex(screen.aggregation_box.findData("avg"))
    assert screen.totals()["total"] == 118.75


def test_every_bar_carries_its_own_number(screen) -> None:
    """Not only the tallest bar: each one says what it is worth."""
    chart = screen.chart
    assert [chart.value_text(index) for index in range(len(chart.series()))] == [
        "300",
        "150",
        "25",
    ]
    assert chart.value_text(99) == ""


def test_every_axis_label_is_a_round_multiple_of_a_round_step(screen) -> None:
    """خطوة المحور من ١/١٫٥/٢/٢٫٥/٥ × قوة عشرة، وكل علامة مضاعف صحيح منها."""
    chart = screen.chart
    ladder = (1.0, 1.5, 2.0, 2.5, 5.0)
    for tallest in (97, 300, 410, 885, 1234, 1_000_000):
        chart.set_series([("أ", tallest / 2), ("ب", float(tallest))])
        values = chart.grid_values()
        assert 4 <= len(values) <= 6, (tallest, values)
        assert values[0] == 0
        assert values[-1] >= tallest, (tallest, values)
        step = values[1]
        for value in values:
            ratio = value / step
            assert abs(ratio - round(ratio)) < 1e-9, (tallest, values)
        magnitude = 10 ** math.floor(math.log10(step))
        mantissa = step / magnitude
        assert any(abs(mantissa - factor) < 1e-9 for factor in ladder), (tallest, step)
        # The top is chosen from the step, so the plot is not half empty.
        assert values[-1] <= tallest * 1.35, (tallest, values)


def test_the_chart_has_a_value_axis_with_gridlines(screen) -> None:
    """Steps from zero to a rounded top, and a drawn line for each."""
    chart = screen.chart
    # عمود أقصر من السقف، عشان خط السقف ما يتغطاش بالعمود والتست يقيس خط مرسوم.
    chart.set_series([("أ", 410.0)])
    values = chart.grid_values()
    assert 4 <= len(values) <= 6
    assert values[0] == 0
    assert values[-1] >= max(value for _label, value in chart.series())
    # A gridline is a row of the grid colour across the plot.
    image = chart.grab().toImage()
    grid = b_theme.tokens()["color"]["light"]["border_subtle"].upper()
    drawn = set()
    for y in range(chart.height()):
        hits = sum(
            1
            for x in range(60, chart.width() - 60)
            if image.pixelColor(x, y).name().upper() == grid
        )
        # The bars cover most of a line, so a tenth of the row is a drawn line.
        if hits > (chart.width() - 120) * 0.1:
            drawn.add(y)
    # كل خط شبكة مرسوم على نفس y بتاع علامته، مش على صف قرّبه.
    _left, top, _right, base = chart._plot()
    ceiling = values[-1]
    for value in values[1:]:
        expected = int(base - (base - top) * (value / ceiling))
        assert any(abs(y - expected) <= 1 for y in drawn), (value, expected, sorted(drawn))


def test_the_chart_exports_a_png_and_an_svg(screen, monkeypatch, tmp_path) -> None:
    """Both buttons write a real file at the path the reader chose."""
    png = tmp_path / "لوحة.png"
    svg = tmp_path / "لوحة.svg"
    answers = iter([(str(png), ""), (str(svg), "")])
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: next(answers))
    )
    screen.export_png_button.click()
    screen.export_svg_button.click()
    assert png.exists()
    assert png.stat().st_size > 1000
    assert svg.exists()
    assert svg.stat().st_size > 500
    assert svg.read_text(encoding="utf-8").lstrip().startswith("<?xml")


def test_a_table_with_no_number_says_so() -> None:
    """A text-only table gets a sentence, not an empty box."""
    connection = duckdb.connect()
    connection.register("src", pd.DataFrame({"name": ["أ", "ب"]}))
    board = DashboardScreen(DuckTableModel(connection, "src"))
    try:
        assert board.empty.isVisible() is False or board.empty.text() != ""
        assert board.empty.text() == "لا يوجد عمود رقمي في هذا الجدول لتحليله"
        assert board.chart.series() == []
    finally:
        board.close()
