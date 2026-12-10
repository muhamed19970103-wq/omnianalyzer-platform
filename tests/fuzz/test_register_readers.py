"""Fuzzing the register readers: any headers, any cells, a typed answer or a typed refusal.

The readers added for the month-end screen take a spreadsheet table and turn it into `Asset`,
`Expense` and `Accrual` objects. They sit between a file the accountant wrote and money checks,
so the contract under fuzzing is:

* a refusal is an `OmniError` with a code — never `KeyError`, `IndexError`, `TypeError`,
  `AttributeError` or a bare `ValueError`;
* a value that is read is read exactly: the asset id is the cell's text, the cost is the cell's
  `Decimal`, and no cell is silently turned into zero;
* a register missing a required header is refused, never read as if the column were empty.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import pyarrow as pa
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from omni.assurance.accruals import accruals_from_table, expenses_from_table
from omni.assurance.depreciation import register_from_table
from omni.core.exceptions import OmniError

SETTINGS = settings(
    max_examples=80,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)

#: Header text a hostile file could carry: Arabic, English, empty, duplicated, padded.
headers = st.text(alphabet=st.characters(max_codepoint=0x06FF), max_size=12)
#: A cell value: nothing, text, a number, a broken number, or a huge one.
cells = st.one_of(
    st.none(),
    st.text(max_size=12),
    st.integers(min_value=-(10**12), max_value=10**12),
    st.decimals(min_value=Decimal("-1e6"), max_value=Decimal("1e6"), places=2),
    st.just(""),
    st.just("null"),
    st.just("0010"),
)


def _table(columns: dict[str, list[Any]]) -> pa.Table:
    return pa.table({name: pa.array(values, type=pa.string()) for name, values in columns.items()})


@SETTINGS
@given(st.lists(st.tuples(headers, st.lists(cells, max_size=3)), max_size=6))
def test_random_headers_never_raise_a_bare_exception(spec: list[tuple[str, list[Any]]]) -> None:
    """Whatever the headers say, the answer is a read, a refusal, or nothing to read."""
    columns: dict[str, list[Any]] = {}
    for name, values in spec:
        columns[name] = [None if value is None else str(value) for value in values]
    try:
        table = _table(columns)
    except (pa.ArrowInvalid, pa.ArrowTypeError):
        return

    for reader in (register_from_table, expenses_from_table, accruals_from_table):
        # A refusal has to be the library's own typed error; anything else fails the test with
        # its own traceback, which is exactly what this fuzz is looking for.
        try:
            reader(table)
        except OmniError as error:
            code = error.code
        else:
            continue
        assert code.startswith("OMNI-ASS-")


@SETTINGS
@given(
    st.text(max_size=12),
    st.decimals(min_value=Decimal("-1e9"), max_value=Decimal("1e9"), places=2),
    st.integers(min_value=1, max_value=600),
    st.dates(min_value=date(1990, 1, 1), max_value=date(2030, 12, 31)),
)
def test_a_readable_register_keeps_every_value_exactly(
    asset_id: str, cost: Decimal, life: int, acquired: date
) -> None:
    """A register that is read is read exactly: no rounding, no dropped cell, no invented zero."""
    table = _table(
        {
            "asset_id": [asset_id],
            "cost": [format(cost, "f")],
            "useful_life_months": [str(life)],
            "acquired_on": [acquired.isoformat()],
        }
    )

    [asset] = register_from_table(table)

    assert asset.asset_id == asset_id
    assert asset.cost == cost
    assert asset.useful_life_months == life
    assert asset.acquired_on == acquired
    assert asset.salvage == Decimal("0")


@SETTINGS
@given(st.text(max_size=12), st.text(max_size=12))
def test_a_cost_that_is_not_a_number_is_refused_with_a_code(cost: str, life: str) -> None:
    """A cost cell that is not an amount stops the read instead of becoming zero."""
    if _is_amount(cost):
        return
    table = _table(
        {
            "asset_id": ["A-1"],
            "cost": [cost],
            "useful_life_months": [life],
            "acquired_on": ["2026-01-01"],
        }
    )

    with pytest.raises(OmniError) as raised:
        register_from_table(table)

    assert raised.value.code == "OMNI-ASS-001"


def _is_amount(text: str) -> bool:
    try:
        Decimal(text)
    except (InvalidOperation, ValueError):
        return False
    return True


@SETTINGS
@given(st.lists(headers, min_size=1, max_size=6))
def test_a_register_without_its_required_headers_is_refused(names: list[str]) -> None:
    """Missing headers are a refusal that names them, not a table read as zeroes."""
    required = {"asset_id", "cost", "useful_life_months", "acquired_on"}
    if required.issubset({name.strip().lower() for name in names}):
        return
    table = _table({name: ["1"] for name in names})

    with pytest.raises(OmniError) as raised:
        register_from_table(table)

    assert raised.value.code == "OMNI-ASS-006"
    assert raised.value.context["missing"]


@given(
    st.lists(
        # A lone surrogate cannot be written into a spreadsheet, and pyarrow refuses to
        # build the column at all, so generating one fails the test's own setup rather
        # than the reader under test.
        st.text(
            alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters=",;|،"),
            min_size=1,
            max_size=8,
        ),
        max_size=5,
    )
)
def test_a_covers_cell_reads_back_as_the_references_it_holds(references: list[str]) -> None:
    """Whatever the separator, the accrual covers exactly the documents written in the cell."""
    separators = [",", ";", "|", "،"]
    cell = separators[len(references) % len(separators)].join(references)
    table = _table(
        {
            "reference": ["AC-1"],
            "account": ["6100"],
            "period": ["2026-01"],
            "amount": ["100"],
            "reversed_in": ["2026-02"],
            "covers": [cell],
        }
    )

    [accrual] = accruals_from_table(table)

    assert accrual.covers == tuple(part.strip() for part in references if part.strip())
