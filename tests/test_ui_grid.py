"""The virtualized grid: ten million rows, one page at a time."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

pytest.importorskip("PySide6")

from omni.ui.grid import LRM, DuckTableModel, PageCache, display_value
from omni.viz.aggregate import register_parquet

FIXTURE = Path("/tmp/viz-10m.parquet")  # noqa: S108 - measured fixture path
ROWS = 10_000_000


def test_page_cache_keeps_the_last_pages_only() -> None:
    cache = PageCache(2)
    for page in range(3):
        cache.put(page, [(page,)])
    assert len(cache) == 2
    assert cache.get(0) is None
    assert cache.get(2) == [(2,)]


def test_numbers_keep_their_sign_at_the_front() -> None:
    # الصيغة اتوحّدت على قاعدة واحدة: الفلوس بخانتين، والرقم على الشاشة
    # بخاناته هو (بلا أصفار زايدة)، وبيزيد لحد ست لو خانتين هيخسروا أكتر من
    # ١٪ من القيمة. رقم من غير عمود معروف مش فلوس، فـ-0.5 بتتكتب -0.5،
    # و0.003785412 بتفضل بست خانات لأن خانتين كانوا هيخسروا ٩٩٪.
    # (الورق بيعمل العكس بحشو خانتين — الشرح في `omni.reporting.numbers`.)
    assert display_value(-0.5) == f"{LRM}-0.5"
    assert display_value(-1234) == f"{LRM}-1,234"
    assert display_value("نص") == "نص"


@pytest.mark.skipif(not FIXTURE.exists(), reason="10M fixture is not on this machine")
def test_ten_million_rows_are_virtualized() -> None:
    connection = duckdb.connect()
    register_parquet(connection, FIXTURE, "src")
    model = DuckTableModel(connection, "src", page_size=128, cache_pages=4)
    assert model.rowCount() == ROWS
    assert model.columnCount() == 5, "four data columns plus the row number"
    assert model.column_label(0) == "#"
    assert model.column_label(1) == "x"
    first = model.row_values(0)
    assert set(first) == {"x", "y", "v", "region"}
    last = model.row_values(ROWS - 1)
    assert isinstance(last["x"], float)
    assert model.fetches == 2
    model.row_values(1)
    assert model.fetches == 2, "a row inside the held page must not refetch"
    stats = model.page_stats()
    assert stats["page_hits"] == 1
    assert stats["page_misses"] == 2


def test_the_row_number_is_a_column_of_its_own() -> None:
    connection = duckdb.connect()
    connection.register("src", __import__("pandas").DataFrame({"a": [1, 2, 3]}))
    numbered = DuckTableModel(connection, "src")
    assert numbered.columnCount() == 2
    assert numbered.is_row_number(0)
    assert numbered.raw_value(2, 0) == 3
    assert numbered.data_column(1) == 0
    plain = DuckTableModel(connection, "src", row_numbers=False)
    assert plain.columnCount() == 1
    assert not plain.is_row_number(0)


@pytest.mark.skipif(not FIXTURE.exists(), reason="10M fixture is not on this machine")
def test_the_grid_answers_any_row_of_the_ten_million() -> None:
    connection = duckdb.connect()
    register_parquet(connection, FIXTURE, "src")
    model = DuckTableModel(connection, "src")
    for row in (0, 4_999_999, ROWS - 1):
        values = model.row_values(row)
        assert 0 <= int(values["region"]) <= 9
