"""Opening a big workbook must not stop the window.

A 50,000-row workbook used to be read on the interface thread: the window
painted nothing for 77 seconds and the machine looked hung. These tests hold
that read to three promises: the call comes back at once, the interface keeps
answering while the file is read, and the rows do arrive.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import duckdb
import openpyxl
import pandas as pd
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from omni.ui.app import main_window
from omni.ui.grid import DuckTableModel

ROWS = 50_000


def _big_workbook(path: Path) -> Path:
    """A workbook with enough rows that reading it takes real time."""
    workbook = openpyxl.Workbook(write_only=True)
    sheet = workbook.create_sheet("data")
    sheet.append(["date", "account", "debit", "credit", "desc", "ref"])
    for index in range(ROWS):
        sheet.append(
            [
                f"2026-01-{index % 28 + 1:02d}",
                f"4000{index % 90:02d}",
                index * 1.5,
                index * 0.5,
                f"قيد {index}",
                f"R{index}",
            ]
        )
    workbook.save(path)
    return path


@pytest.fixture(scope="module")
def big_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One 50,000-row workbook for every test in this module."""
    return _big_workbook(tmp_path_factory.mktemp("big") / "كبير.xlsx")


def _window() -> Any:
    """A window with something open, so the shell has a table to replace."""
    frame = pd.DataFrame({"finding": ["نقص مستندات", "خطأ تسجيل"], "amount": [1200.5, -350.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    return main_window(
        DuckTableModel(connection, "src"), dataset_label="تجربة", with_shell=True
    )


def test_the_call_comes_back_before_the_file_is_read(big_file: Path) -> None:
    """Opening a big workbook returns in a moment, not after the read."""
    window = _window()
    started = time.perf_counter()
    window.shell.load_path(big_file)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, f"the interface thread was held for {elapsed:.2f}s before it came back"
    loader = window.shell.loader
    assert loader is not None
    assert loader.is_running()
    window.shell.wait_for_load()
    window.close()


def test_the_window_answers_while_the_file_is_read(big_file: Path) -> None:
    """A timer still fires while the workbook is being read."""
    window = _window()
    ticks: list[int] = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start()
    window.shell.load_path(big_file)
    application = QApplication.instance()
    assert application is not None
    application.processEvents()
    loader = window.shell.loader
    running = loader is not None and loader.is_running()
    timer.stop()
    assert running, "the read finished before the test could look at it"
    assert ticks, "no event was handled while the workbook was being read"
    window.shell.wait_for_load()
    window.close()


def test_the_rows_of_the_big_file_do_arrive(big_file: Path) -> None:
    """The read ends with the whole sheet on screen, not a partial table.

    The bound is relative to this machine: the same workbook is read once here,
    on the calling thread, and the load behind the window has to stay inside a
    few times that. An absolute number was a promise about the machine the suite
    happens to run on - sixty seconds is generous on a fast box and impossible on
    a slow one, and the defect this guards is "the window stops answering", not
    "this computer is slow". The interface-answering promise is the test above.
    """
    baseline_started = time.perf_counter()
    plain = pd.read_excel(big_file, sheet_name="data")
    baseline = time.perf_counter() - baseline_started
    assert len(plain) == ROWS, "the workbook on disk is not the one this test wrote"

    window = _window()
    started = time.perf_counter()
    window.shell.load_path(big_file)
    window.shell.wait_for_load(timeout=300.0)
    elapsed = time.perf_counter() - started
    assert window.grid.model().rowCount() == ROWS
    assert elapsed < max(60.0, baseline * 4), (
        f"the load took {elapsed:.1f}s against a {baseline:.1f}s plain read of the same file"
    )
    window.close()
