"""Formula versus cached value, and hardcoded-versus-formula detection.

We do not reimplement Excel. We evaluate a small, well-defined subset (numbers,
cell references, ``+ - * / ^``, parentheses, and ``SUM``/``AVERAGE``/``MIN``/``MAX``
over ranges) and compare that with the value Excel stored in the file. When the
two disagree, or when the formula is outside the supported subset, the cell is
reported as *not compared* rather than silently passed.

The point of the exercise is auditability: a workbook whose cached values do not
match its formulas is a workbook whose numbers cannot be trusted, and that must
be visible in the report instead of discovered in a meeting.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from omni.ingest.locale import EN_US, parse_number
from omni.ingest.models import CellRef, FormulaAudit
from omni.ingest.reports import FormulaCell

TOLERANCE: Final[Decimal] = Decimal("1e-9")
TOKEN: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:(?P<number>\d+(?:\.\d+)?)|(?P<ref>\$?[A-Z]{1,3}\$?\d+)|(?P<func>SUM|AVERAGE|MIN|MAX)"
    r"|(?P<op>[-+*/^(),:])|(?P<other>[A-Za-z_]+))"
)
SUPPORTED_FUNCTIONS: Final[frozenset[str]] = frozenset({"SUM", "AVERAGE", "MIN", "MAX"})


class UnsupportedFormula(Exception):
    """Raised internally when a formula is outside the evaluated subset."""


def _tokens(formula: str) -> list[tuple[str, str]]:
    text = formula.lstrip("=")
    position = 0
    out: list[tuple[str, str]] = []
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise UnsupportedFormula(text[position:])
        position = match.end()
        kind = match.lastgroup or "other"
        out.append((kind, match.group(kind)))
    return out


@dataclass(slots=True)
class _Parser:
    tokens: list[tuple[str, str]]
    cells: dict[tuple[int, int], Decimal]
    index: int = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def take(self) -> tuple[str, str]:
        token = self.tokens[self.index]
        self.index += 1
        return token

    def parse(self) -> Decimal:
        value = self.expression()
        if self.peek() is not None:
            raise UnsupportedFormula("trailing tokens")
        return value

    def expression(self) -> Decimal:
        value = self.term()
        while (token := self.peek()) is not None and token[1] in {"+", "-"}:
            self.take()
            right = self.term()
            value = value + right if token[1] == "+" else value - right
        return value

    def term(self) -> Decimal:
        value = self.power()
        while (token := self.peek()) is not None and token[1] in {"*", "/"}:
            self.take()
            right = self.power()
            if token[1] == "/":
                if right == 0:
                    raise UnsupportedFormula("division by zero")
                value = value / right
            else:
                value = value * right
        return value

    def power(self) -> Decimal:
        value = self.atom()
        while (token := self.peek()) is not None and token[1] == "^":
            self.take()
            value = value ** int(self.atom())
        return value

    def atom(self) -> Decimal:
        token = self.peek()
        if token is None:
            raise UnsupportedFormula("unexpected end")
        kind, text = self.take()
        if kind == "number":
            return Decimal(text)
        if kind == "ref":
            row, column = _parse_ref(text)
            if (row, column) not in self.cells:
                raise UnsupportedFormula("reference to an empty or missing cell")
            return self.cells[(row, column)]
        if kind == "op" and text == "-":
            return -self.atom()
        if kind == "op" and text == "+":
            return self.atom()
        if kind == "op" and text == "(":
            value = self.expression()
            closing = self.take()
            if closing[1] != ")":
                raise UnsupportedFormula("missing closing parenthesis")
            return value
        if kind == "func":
            if text not in SUPPORTED_FUNCTIONS:
                raise UnsupportedFormula(text)
            opening = self.take()
            if opening[1] != "(":
                raise UnsupportedFormula("function without arguments")
            values = self.arguments()
            if not values:
                raise UnsupportedFormula("empty function arguments")
            if text == "SUM":
                return sum(values, Decimal(0))
            if text == "AVERAGE":
                return sum(values, Decimal(0)) / len(values)
            if text == "MIN":
                return min(values)
            return max(values)
        raise UnsupportedFormula(text)

    def arguments(self) -> list[Decimal]:
        values: list[Decimal] = []
        while True:
            token = self.peek()
            if token is None:
                raise UnsupportedFormula("unterminated arguments")
            if token[1] == ")":
                self.take()
                return values
            first = self.peek()
            second = self.tokens[self.index + 1] if self.index + 1 < len(self.tokens) else None
            third = self.tokens[self.index + 2] if self.index + 2 < len(self.tokens) else None
            if (
                first is not None
                and second is not None
                and third is not None
                and first[0] == "ref"
                and second[1] == ":"
                and third[0] == "ref"
            ):
                self.index += 3
                values.extend(self._range_values(first[1], third[1]))
            else:
                values.append(self.expression())
            separator = self.peek()
            if separator is not None and separator[1] == ",":
                self.take()
                continue
            if separator is not None and separator[1] == ")":
                continue
            raise UnsupportedFormula("unexpected argument separator")

    def _range_values(self, start: str, end: str) -> list[Decimal]:
        row_a, col_a = _parse_ref(start)
        row_b, col_b = _parse_ref(end)
        out: list[Decimal] = []
        for row in range(min(row_a, row_b), max(row_a, row_b) + 1):
            for column in range(min(col_a, col_b), max(col_a, col_b) + 1):
                if (row, column) in self.cells:
                    out.append(self.cells[(row, column)])
        return out


def _parse_ref(reference: str) -> tuple[int, int]:
    cleaned = reference.replace("$", "").upper()
    letters = "".join(char for char in cleaned if char.isalpha())
    digits = "".join(char for char in cleaned if char.isdigit())
    column = 0
    for char in letters:
        column = column * 26 + (ord(char) - ord("A") + 1)
    return int(digits) - 1, column - 1


def evaluate(formula: str, cells: dict[tuple[int, int], Decimal]) -> Decimal:
    """Evaluate a supported formula against a cell grid."""
    return _Parser(_tokens(formula), cells).parse()


def _grid(rows: Sequence[Sequence[Any]]) -> dict[tuple[int, int], Decimal]:
    grid: dict[tuple[int, int], Decimal] = {}
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            if value is None:
                continue
            number = parse_number(str(value), EN_US)
            if number is not None:
                grid[(row_index, column_index)] = number
    return grid


def audit_formulas(
    cells: Sequence[FormulaCell],
    sheet_rows: dict[str, Sequence[Sequence[Any]]],
) -> tuple[list[FormulaAudit], list[CellRef], int]:
    """Compare cached values with recomputation; return audits, suspects and skips.

    ``suspects`` are numeric cells in a column where most other cells are
    formulas: the classic "someone typed a number over the formula" case.
    """
    audits: list[FormulaAudit] = []
    skipped = 0
    formula_columns: dict[tuple[str, int], int] = {}
    formula_cells_set: set[tuple[str, int, int]] = set()
    for cell in cells:
        key = (cell.sheet, cell.column)
        formula_columns[key] = formula_columns.get(key, 0) + 1
        formula_cells_set.add((cell.sheet, cell.row, cell.column))

    grids: dict[str, dict[tuple[int, int], Decimal]] = {}
    for cell in cells:
        rows = sheet_rows.get(cell.sheet, ())
        if cell.sheet not in grids:
            grids[cell.sheet] = _grid(rows)
        cached_number = (
            parse_number(str(cell.cached), EN_US) if cell.cached not in (None, "") else None
        )
        try:
            recomputed = evaluate(cell.formula, grids[cell.sheet])
        except (UnsupportedFormula, InvalidOperation, ArithmeticError, KeyError):
            skipped += 1
            continue
        agrees = cached_number is not None and abs(cached_number - recomputed) <= TOLERANCE
        audits.append(
            FormulaAudit(
                sheet=cell.sheet,
                row=cell.row,
                column=cell.column,
                formula=cell.formula,
                cached=None if cached_number is None else str(cached_number),
                recomputed=str(recomputed),
                agrees=agrees,
            )
        )

    suspects: list[CellRef] = []
    for sheet, rows in sheet_rows.items():
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                if (sheet, row_index, column_index) in formula_cells_set:
                    continue
                if value is None or str(value).strip() == "":
                    continue
                if parse_number(str(value), EN_US) is None:
                    continue
                column_formulas = formula_columns.get((sheet, column_index), 0)
                if column_formulas >= 2:
                    suspects.append(
                        CellRef(
                            source_id="",
                            sheet=sheet,
                            row=row_index,
                            column=column_index,
                        )
                    )
    return audits, suspects, skipped
