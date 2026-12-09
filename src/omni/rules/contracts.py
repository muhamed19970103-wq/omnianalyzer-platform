"""Schema contracts: what a table must look like, checked against what it is.

A contract is data too. It names the columns, their types, their nullability and
the limits a value may not cross, and checking it produces a report instead of a
boolean, so a broken upstream export says which column broke and how.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from omni.core.exceptions import OmniError
from omni.readers.tabular import Schema

DType = Literal["money", "decimal", "integer", "text", "date", "boolean", "quantity"]

_ARROW_TO_DTYPE: tuple[tuple[str, DType], ...] = (
    ("decimal", "money"),
    ("double", "decimal"),
    ("float", "decimal"),
    ("int", "integer"),
    ("string", "text"),
    ("large_string", "text"),
    ("date", "date"),
    ("timestamp", "date"),
    ("bool", "boolean"),
)


class ContractError(OmniError):
    """Raised when a contract cannot be built or a row cannot be checked."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RULES-040", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a code from the rules range."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class ColumnContract:
    """What one column must be."""

    name: str
    dtype: DType
    nullable: bool = True
    required: bool = False
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    allowed: tuple[str, ...] = ()
    pattern: str | None = None
    max_length: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "name": self.name,
            "dtype": self.dtype,
            "nullable": self.nullable,
            "required": self.required,
            "min_value": str(self.min_value) if self.min_value is not None else None,
            "max_value": str(self.max_value) if self.max_value is not None else None,
            "allowed": list(self.allowed),
            "pattern": self.pattern,
            "max_length": self.max_length,
        }


@dataclass(frozen=True, slots=True)
class TableContract:
    """What a table must look like."""

    name: str
    columns: tuple[ColumnContract, ...]
    primary_key: tuple[str, ...] = ()
    allow_extra_columns: bool = False

    def column(self, name: str) -> ColumnContract | None:
        """Return the contract for one column, when it has one."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "name": self.name,
            "columns": [column.to_dict() for column in self.columns],
            "primary_key": list(self.primary_key),
            "allow_extra_columns": self.allow_extra_columns,
        }


@dataclass(frozen=True, slots=True)
class ContractDrift:
    """One difference between the contract and the data."""

    kind: str
    column: str
    expected: str = ""
    actual: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "kind": self.kind,
            "column": self.column,
            "expected": self.expected,
            "actual": self.actual,
        }


@dataclass(frozen=True, slots=True)
class RowViolation:
    """One row that broke one column contract."""

    row_index: int
    column: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {"row_index": self.row_index, "column": self.column, "reason": self.reason}


@dataclass(slots=True)
class ContractReport:
    """The full result of checking a contract."""

    contract: str
    schema_drift: list[ContractDrift] = field(default_factory=list)
    row_violations: list[RowViolation] = field(default_factory=list)
    rows_checked: int = 0

    @property
    def ok(self) -> bool:
        """True when the schema matched and no row broke the contract."""
        return not self.schema_drift and not self.row_violations

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "contract": self.contract,
            "ok": self.ok,
            "schema_drift": [drift.to_dict() for drift in self.schema_drift],
            "row_violations": [violation.to_dict() for violation in self.row_violations],
            "rows_checked": self.rows_checked,
        }


def dtype_for_arrow(type_name: str) -> DType:
    """Map an Arrow type name to a contract data type."""
    lowered = type_name.lower()
    for marker, dtype in _ARROW_TO_DTYPE:
        if lowered.startswith(marker):
            return dtype
    raise ContractError(
        "no contract type matches this Arrow type",
        code="OMNI-RULES-041",
        context={"type": type_name},
    )


def contract_from_schema(schema: Schema, *, name: str) -> TableContract:
    """Build a contract that describes an existing schema exactly."""
    return TableContract(
        name=name,
        columns=tuple(
            ColumnContract(
                name=column.name,
                dtype=dtype_for_arrow(column.type),
                nullable=column.nullable,
                required=not column.nullable,
            )
            for column in schema.columns
        ),
    )


def check_schema(contract: TableContract, schema: Schema) -> list[ContractDrift]:
    """Compare a contract with the schema a file actually has."""
    drifts: list[ContractDrift] = []
    actual = {column.name: column for column in schema.columns}
    for column in contract.columns:
        present = actual.get(column.name)
        if present is None:
            drifts.append(ContractDrift("missing_column", column.name, column.dtype, ""))
            continue
        actual_dtype = dtype_for_arrow(present.type)
        if actual_dtype != column.dtype:
            drifts.append(ContractDrift("type_changed", column.name, column.dtype, actual_dtype))
        if present.nullable and not column.nullable:
            drifts.append(ContractDrift("nullability_changed", column.name, "not null", "nullable"))
    if not contract.allow_extra_columns:
        known = {column.name for column in contract.columns}
        for name in sorted(set(actual) - known):
            drifts.append(ContractDrift("extra_column", name, "", actual[name].type))
    return drifts


def check_rows(contract: TableContract, rows: Iterable[Mapping[str, Any]]) -> list[RowViolation]:
    """Check every row against every column contract."""
    violations: list[RowViolation] = []
    patterns = {
        column.name: re.compile(column.pattern) for column in contract.columns if column.pattern
    }
    for index, row in enumerate(rows):
        for column in contract.columns:
            value = row.get(column.name)
            if value is None or value == "":
                if column.required:
                    violations.append(RowViolation(index, column.name, "required value is missing"))
                continue
            if column.dtype in {"money", "decimal", "quantity", "integer"}:
                try:
                    number = Decimal(str(value))
                except (InvalidOperation, ValueError):
                    violations.append(RowViolation(index, column.name, "value is not a number"))
                    continue
                if column.min_value is not None and number < column.min_value:
                    violations.append(
                        RowViolation(index, column.name, f"{number} is below {column.min_value}")
                    )
                if column.max_value is not None and number > column.max_value:
                    violations.append(
                        RowViolation(index, column.name, f"{number} is above {column.max_value}")
                    )
            text = str(value)
            if column.allowed and text not in column.allowed:
                violations.append(
                    RowViolation(index, column.name, f"{text!r} is not an allowed value")
                )
            if column.max_length is not None and len(text) > column.max_length:
                violations.append(
                    RowViolation(index, column.name, f"longer than {column.max_length} characters")
                )
            pattern = patterns.get(column.name)
            if pattern is not None and not pattern.fullmatch(text):
                violations.append(
                    RowViolation(index, column.name, "value does not match the pattern")
                )
    return violations


def check_contract(
    contract: TableContract,
    *,
    schema: Schema | None = None,
    rows: Sequence[Mapping[str, Any]] | None = None,
) -> ContractReport:
    """Check a schema and/or rows against one contract."""
    report = ContractReport(contract=contract.name)
    if schema is not None:
        report.schema_drift = check_schema(contract, schema)
    if rows is not None:
        report.rows_checked = len(rows)
        report.row_violations = check_rows(contract, rows)
    return report
