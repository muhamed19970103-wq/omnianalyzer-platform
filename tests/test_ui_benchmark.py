"""The ten-million-row benchmark, automated and skipped honestly when absent."""

from __future__ import annotations

import os
import time
from pathlib import Path

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel

FIXTURE = Path("/tmp/viz-10m.parquet")  # noqa: S108 - the fixture path is fixed
FIRST_PAGE_BUDGET_MS = 1_500.0
CACHED_PAGE_BUDGET_MS = 200.0


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app()


@pytest.mark.usefixtures("app")
def test_ten_million_rows_answer_a_page_within_budget() -> None:
    """Measured on the real fixture; skipped with a reason when it is absent."""
    if not FIXTURE.exists():
        pytest.skip(f"لم يُختبر: العيّنة {FIXTURE} غير موجودة على هذه الماكينة")
    connection = duckdb.connect()
    # The path is a module constant, not input: nothing here comes from a user.
    connection.execute(f"CREATE VIEW big AS SELECT * FROM read_parquet('{FIXTURE}')")  # noqa: S608
    model = DuckTableModel(connection, "big")
    assert model.rowCount() == 10_000_000
    start = time.perf_counter()
    model.data(model.index(9_999_999, 1))
    first_ms = (time.perf_counter() - start) * 1000
    start = time.perf_counter()
    model.data(model.index(9_999_999, 2))
    cached_ms = (time.perf_counter() - start) * 1000
    print(f"first page {first_ms:.2f} ms, cached {cached_ms:.2f} ms")  # noqa: T201 - the timing is the evidence
    assert first_ms < FIRST_PAGE_BUDGET_MS
    assert cached_ms < CACHED_PAGE_BUDGET_MS
