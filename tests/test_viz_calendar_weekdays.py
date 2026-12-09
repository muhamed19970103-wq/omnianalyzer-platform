"""Every date sits on the weekday it actually falls on.

numpy counts days from 1970-01-01, which was a Thursday, while a calendar grid
starts on Sunday. Reading the day number modulo seven without that offset puts
every date four rows from its weekday, so a chart of daily activity shows the
wrong days and looks perfectly normal while doing it.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from omni.viz import marks_extra

#: Days since 1970-01-01, the scale the drawer works in.
EPOCH = dt.date(1970, 1, 1)

#: Sunday-first row of each weekday, written out here rather than read back from
#: the code under test.
EXPECTED_ROW = {
    "Sunday": 0,
    "Monday": 1,
    "Tuesday": 2,
    "Wednesday": 3,
    "Thursday": 4,
    "Friday": 5,
    "Saturday": 6,
}


def _day_number(value: str) -> int:
    return (dt.date.fromisoformat(value) - EPOCH).days


def test_a_thursday_lands_on_the_thursday_row() -> None:
    # 2026-10-01 is a Thursday; 1970-01-01 was too, and both must agree.
    rows, _weeks = marks_extra.calendar_cells(np.array([_day_number("2026-10-01")]))

    assert int(rows[0]) == EXPECTED_ROW["Thursday"]


@pytest.mark.parametrize("name", sorted(EXPECTED_ROW))
def test_every_weekday_lands_on_its_own_row(name: str) -> None:
    # 2026-10-04 is a Sunday, so the seven days from it cover one of each.
    sunday = dt.date(2026, 10, 4)
    day = _day_number((sunday + dt.timedelta(days=EXPECTED_ROW[name])).isoformat())
    rows, _weeks = marks_extra.calendar_cells(np.array([day]))

    assert int(rows[0]) == EXPECTED_ROW[name]


def test_a_week_shares_one_column_and_the_next_week_moves_one_across() -> None:
    days = np.array([_day_number(f"2026-10-{day:02d}") for day in range(1, 12)])
    _rows, weeks = marks_extra.calendar_cells(days)

    # 1 Oct 2026 is a Thursday: its week runs from 27 Sep, and the next Sunday
    # (4 Oct) opens the following column.
    assert list(weeks[:4]) == [0, 0, 0, 1]
    # 11 Oct is a Sunday, so it opens the third column.
    assert list(weeks[4:]) == [1, 1, 1, 1, 1, 1, 2]


def test_consecutive_days_advance_one_row_and_wrap_at_the_week() -> None:
    days = np.arange(_day_number("2026-10-01"), _day_number("2026-10-09"))
    rows, _weeks = marks_extra.calendar_cells(days)

    steps = np.diff(rows) % marks_extra.DAYS_IN_WEEK
    assert list(steps) == [1] * len(steps)
