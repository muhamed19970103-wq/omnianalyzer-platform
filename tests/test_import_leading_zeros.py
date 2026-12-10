"""An account code keeps its leading zeros; a number stays a number.

A chart of accounts is full of codes like ``0010`` and ``007``. Reading them as integers
merges different accounts into one, so the rule is: a column whose values are all integer
digits and at least one of them is zero-padded stays text, and every cell is kept exactly as
written. A column of plain integers is still a number, and money is still ``Decimal``.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from omni.api import load_table
from omni.ingest.infer import infer_column, infer_table
from omni.ingest.models import ColumnKind

ARABIC_TEN = "\u0660\u0660\u0661\u0660"  # ٠٠١٠


def _write(folder: Path, rows: list[str], name: str = "codes.csv") -> Path:
    path = folder / name
    path.write_text("code\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (["0010"], ["0010"]),
        (["007"], ["007"]),
        (["0010", "0011", "0100"], ["0010", "0011", "0100"]),
        (["0010", "abc"], ["0010", "abc"]),
        # A mixed column is still a code column: the zero-padded member decides, because a
        # number cannot hold the zero and the two rows would otherwise be silently merged.
        (["0010", "250"], ["0010", "250"]),
        ([ARABIC_TEN], [ARABIC_TEN]),
    ],
)
def test_a_zero_padded_column_reads_back_exactly_as_written(
    tmp_path: Path, rows: list[str], expected: list[str]
) -> None:
    frame = load_table(_write(tmp_path, rows)).frame

    assert frame["code"].to_list() == expected


@pytest.mark.parametrize(("rows", "expected"), [(["10", "250"], [10, 250]), (["0"], [0])])
def test_a_column_of_plain_integers_is_still_a_number(
    tmp_path: Path, rows: list[str], expected: list[int]
) -> None:
    frame = load_table(_write(tmp_path, rows)).frame

    assert frame["code"].to_list() == expected


def test_money_is_still_an_exact_decimal(tmp_path: Path) -> None:
    frame = load_table(_write(tmp_path, ["0.50", "12.75"])).frame

    assert frame["code"].to_list() == [Decimal("0.5000"), Decimal("12.7500")]


def test_the_ingest_inference_agrees_with_the_loader(tmp_path: Path) -> None:
    profile = infer_column("code", ["0010", "0011"])
    assert profile.kind is ColumnKind.TEXT

    assert infer_column("amount", ["10", "250"]).kind is ColumnKind.INTEGER

    _profiles, table = infer_table(["code"], [["0010"], ["0011"]])
    assert table["code"].to_pylist() == ["0010", "0011"]


def test_the_documented_rule_is_the_one_the_code_applies() -> None:
    from omni.core.codes import keeps_leading_zeros  # noqa: PLC0415 - the rule under test

    assert keeps_leading_zeros(["0010", "250"]) is True
    assert keeps_leading_zeros(["10", "250"]) is False
    assert keeps_leading_zeros(["0", "250"]) is False
    assert keeps_leading_zeros(["0.50", "12.75"]) is False
    assert keeps_leading_zeros([ARABIC_TEN]) is True
