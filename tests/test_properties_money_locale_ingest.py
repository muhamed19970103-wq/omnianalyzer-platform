"""P1-56: property-based tests for the three invariants that every input must satisfy.

The suite already proves the same things on examples: one amount, one CSV, one ledger. These
hold them for *every* input Hypothesis can build, which is where the arithmetic, the locale
parser and the import round trip actually live:

* money is a ``Decimal`` and stays exact through a sum, in any order;
* a number written with a thousands separator and a decimal separator parses back to itself, and
  text that is not a number is refused instead of guessed at;
* every cell written to a CSV comes back from the import unchanged, including a comma, a quote,
  a newline and Arabic inside the cell;
* a ledger that balances never raises an unbalanced-entry finding, and one that does not balance
  always does.
"""

from __future__ import annotations

import csv
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

import duckdb
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from omni.api import load_table
from omni.assurance.engine import View, run_assurance
from omni.fiscal.money import money, sum_money
from omni.imports.service import ImportRequest, execute
from omni.ingest.locale import EN_US, parse_number

SETTINGS = settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)

#: An amount with two decimals: what a ledger actually holds.
amounts = st.decimals(
    min_value=Decimal("-1000000"),
    max_value=Decimal("1000000"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)
#: A cell a user could type: Arabic, a comma, a quote, a newline, a number.
cells = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",), max_codepoint=0x06FF),
    max_size=20,
)


@SETTINGS
@given(st.lists(amounts, max_size=20))
def test_a_sum_of_money_is_exact_and_order_independent(values: list[Decimal]) -> None:
    """Every amount is a Decimal, and the sum does not depend on the order it is added in."""
    total = sum_money(values)
    backwards = sum_money(reversed(values))
    expected = sum(values, Decimal("0"))

    assert isinstance(total, Decimal)
    assert total == backwards
    # Compared against plain Decimal addition, not against ``money()``: if the rounding law
    # were wrong, both sides of a comparison through ``money()`` would be wrong together.
    assert total == expected


@SETTINGS
@given(amounts)
def test_a_formatted_amount_parses_back_to_itself(value: Decimal) -> None:
    """The parser reads back exactly what the locale wrote, without rounding it."""
    written = f"{value:,.2f}"
    parsed = parse_number(written, EN_US)

    # The value is already at two places, so nothing here needs rounding: the parser has to
    # return it unchanged. Comparing against ``money()`` would hide a rounding defect, because
    # both sides would round the same way.
    assert parsed == value
    assert money(value) == value


@SETTINGS
@given(st.text(max_size=12))
def test_text_that_is_not_a_number_is_refused_not_guessed(text: str) -> None:
    """A cell with no number in it comes back as nothing, never as an invented zero."""
    if any(character.isdigit() for character in text):
        return
    assert parse_number(text, EN_US) is None


@SETTINGS
@given(st.lists(st.lists(cells, min_size=1, max_size=4), min_size=1, max_size=8))
def test_every_cell_survives_the_csv_round_trip(rows: list[list[str]]) -> None:
    """Every row written comes back, and every cell equals the text that was written.

    An empty cell reads as null rather than as an empty string, which is how the importer
    marks "no value"; the row itself is still there. A cell the column types as a number is
    compared by value, because "0" coming back as 0 is the importer typing the column, not
    changing the cell.
    """
    width = len(rows[0])
    grid = [row + [""] * (width - len(row)) if len(row) < width else row[:width] for row in rows]

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cells.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow([f"c{index}" for index in range(width)])
            writer.writerows(grid)
        frame = load_table(path).frame

    assert frame.height == len(grid)
    for index, row in enumerate(grid):
        read = [frame[f"c{column}"][index] for column in range(width)]
        for cell, value in zip(row, read, strict=True):
            assert _reads_back(cell, value), f"{cell!r} came back as {value!r}"


#: Words the importer reads as "no value". Measured, not assumed: see the pinning test below.
NULL_WORDS = {"null", "na", "n/a", "nan"}


def _reads_back(cell: str, value: object) -> bool:
    """Whether ``value`` is the cell the user wrote, after the importer's typing and null words."""
    if not cell or cell.strip().lower() in NULL_WORDS:
        return value is None
    if isinstance(value, str):
        return value == cell
    try:
        return Decimal(str(value)) == Decimal(cell)
    except InvalidOperation:
        return False


def test_the_words_the_importer_reads_as_missing_are_the_measured_ones(tmp_path: Path) -> None:
    """A cell holding one of these words is a missing value; anything else stays text."""
    words = ["null", "NULL", "NA", "N/A", "nan", "None", "-", "0"]
    path = tmp_path / "words.csv"
    path.write_text("c0\n" + "\n".join(words) + "\n", encoding="utf-8")

    frame = load_table(path).frame

    read = frame["c0"].to_list()
    assert read[:5] == [None] * 5
    # "0" stays text here because the rest of the column is text: the importer types the whole
    # column, not the cell. A column whose only value is "0" reads back as the number 0.
    assert read[5:] == ["None", "-", "0"]

    only_zero = tmp_path / "zero.csv"
    only_zero.write_text("c0\n0\n", encoding="utf-8")
    assert load_table(only_zero).frame["c0"].to_list() == [0]


def _assure(rows: list[tuple[str, str, float, float]], folder: Path) -> list[str]:
    """Register a small ledger and return the rule ids that fired."""
    path = folder / "ledger.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["entry", "account", "debit", "credit"])
        writer.writerows(rows)
    connection = duckdb.connect()
    try:
        execute(ImportRequest(path=path, table_name="src"), connection)
        findings = run_assurance(
            connection,
            View(
                name="src",
                entry_column="entry",
                account_column="account",
                debit_column="debit",
                credit_column="credit",
            ),
            rules=["UNBALANCED_ENTRY"],
        )
    finally:
        connection.close()
    return [finding.rule_id for finding in findings]


@SETTINGS
@given(st.integers(min_value=1, max_value=5000), st.booleans())
def test_a_balanced_ledger_is_never_flagged_and_an_unbalanced_one_always_is(
    piasters: int, balanced: bool
) -> None:
    """Balance is decided by the numbers, whatever they are."""
    amount = Decimal(piasters) / 100
    credit = amount if balanced else amount - Decimal("0.01")
    rows = [("E1", "1000", float(amount), 0.0), ("E1", "2000", 0.0, float(credit))]

    with tempfile.TemporaryDirectory() as folder:
        fired = _assure(rows, Path(folder))

    assert ("UNBALANCED_ENTRY" in fired) is (not balanced)
