"""The formula evaluator: what it computes, and what it refuses to guess."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.ingest.formulas import UnsupportedFormula, audit_formulas, evaluate
from omni.ingest.reports import FormulaCell, _ref_to_row_col


def test_arithmetic_and_references() -> None:
    cells = {(0, 0): Decimal("10"), (0, 1): Decimal("4"), (1, 0): Decimal("2")}
    assert evaluate("=A1+B1", cells) == Decimal("14")
    assert evaluate("=A1-B1", cells) == Decimal("6")
    assert evaluate("=A1*B1", cells) == Decimal("40")
    assert evaluate("=A1/B1", cells) == Decimal("2.5")
    assert evaluate("=A2^3", cells) == Decimal("8")
    assert evaluate("=-(A1+B1)", cells) == Decimal("-14")
    assert evaluate("=(A1+B1)*2", cells) == Decimal("28")


def test_aggregate_functions_over_a_range() -> None:
    cells = {(0, 0): Decimal("1"), (1, 0): Decimal("2"), (2, 0): Decimal("3")}
    assert evaluate("=SUM(A1:A3)", cells) == Decimal("6")
    assert evaluate("=AVERAGE(A1:A3)", cells) == Decimal("2")
    assert evaluate("=MIN(A1:A3)", cells) == Decimal("1")
    assert evaluate("=MAX(A1:A3)", cells) == Decimal("3")


@pytest.mark.parametrize(
    "formula",
    ["=VLOOKUP(A1,B1:C9,2)", "=A1+", "=SUM(", "=B9", "=SUM()"],
)
def test_unsupported_or_broken_formulas_are_refused(formula: str) -> None:
    cells = {(0, 0): Decimal("1")}
    with pytest.raises(UnsupportedFormula):
        evaluate(formula, cells)


def test_division_by_zero_is_refused_not_invented() -> None:
    # The audit counts this as skipped: the cell keeps whatever Excel cached and
    # the engine reports the skip instead of writing a made-up number.
    with pytest.raises(UnsupportedFormula):
        evaluate("=A1/B1", {(0, 0): Decimal("1"), (0, 1): Decimal("0")})


def test_ref_to_row_col_is_zero_based() -> None:
    assert _ref_to_row_col("A1") == (0, 0)
    assert _ref_to_row_col("C7") == (6, 2)


def test_audit_marks_agreement_disagreement_and_skips() -> None:
    rows = [[Decimal("2"), Decimal("3"), None]]
    cells = [
        FormulaCell(sheet="s", row=0, column=2, formula="=A1+B1", cached="5"),
        FormulaCell(sheet="s", row=1, column=2, formula="=A1*B1", cached="7"),
        FormulaCell(sheet="s", row=2, column=2, formula="=VLOOKUP(A1,B1:C9,2)", cached=None),
    ]
    audits, _suspects, skipped = audit_formulas(cells, {"s": rows})
    assert skipped == 1
    assert [audit.agrees for audit in audits] == [True, False]
    assert audits[1].recomputed == "6"


def test_hardcoded_number_in_a_formula_column_is_a_suspect() -> None:
    rows = [
        ["item", "total"],
        ["a", Decimal("10")],
        ["b", Decimal("20")],
        ["c", Decimal("99")],
        ["d", Decimal("40")],
    ]
    cells = [
        FormulaCell(sheet="s", row=1, column=1, formula="=A2*1", cached="10"),
        FormulaCell(sheet="s", row=2, column=1, formula="=A3*1", cached="20"),
        FormulaCell(sheet="s", row=4, column=1, formula="=A5*1", cached="40"),
    ]
    _audits, suspects, _skipped = audit_formulas(cells, {"s": rows})
    assert any(suspect.row == 3 and suspect.column == 1 for suspect in suspects)
