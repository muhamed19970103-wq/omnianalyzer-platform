"""Schema drift: a saved contract against the source as it is now.

Phase 5 asks for schema-drift tests on the connector layer, and the reason is
practical: an ERP export gains a column, a database table loses one, a date column
becomes a timestamp. A reader that maps by position or by name and says nothing
produces a table that is wrong in a way nobody sees until a number is questioned.

So the contract is data. :class:`TableContract` records the table and its columns
as they were when the import was reviewed; :func:`compare_contract` reports every
difference by name and kind. Nothing is coerced: a changed column is a reported
change, not a silent conversion.

:func:`header_drift` does the same job for an ERP export header, which is the
drift an adapter sees first.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.connectors.base import ConnectorError, TableInfo
from omni.connectors.erp import ErpProfile

#: The change kinds a report can carry.
ADDED: str = "added"
REMOVED: str = "removed"
TYPE_CHANGED: str = "type_changed"
NULLABILITY_CHANGED: str = "nullability_changed"

#: Bumped when the contract file format changes shape.
CONTRACT_VERSION: int = 1


@dataclass(frozen=True, slots=True)
class ColumnContract:
    """One column as the reviewed import expects it."""

    name: str
    type_name: str
    nullable: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the contract file."""
        return {"name": self.name, "type_name": self.type_name, "nullable": self.nullable}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ColumnContract:
        """Read one column, refusing a record that does not name itself."""
        name = str(data.get("name", "")).strip()
        type_name = str(data.get("type_name", "")).strip()
        if not name or not type_name:
            raise ConnectorError(
                "a contract column needs a name and a type",
                code="OMNI-CON-071",
                context={"column": dict(data)},
            )
        return cls(name=name, type_name=type_name, nullable=bool(data.get("nullable", True)))


@dataclass(frozen=True, slots=True)
class TableContract:
    """A table's shape as reviewed, so the next read can be compared with it."""

    table: str
    columns: tuple[ColumnContract, ...]

    @classmethod
    def from_table(cls, table: TableInfo) -> TableContract:
        """Freeze the shape a connector just reported."""
        return cls(
            table=table.name,
            columns=tuple(
                ColumnContract(
                    name=column.name, type_name=column.type_name, nullable=column.nullable
                )
                for column in table.columns
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the contract file."""
        return {
            "contract_version": CONTRACT_VERSION,
            "table": self.table,
            "columns": [column.to_dict() for column in self.columns],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TableContract:
        """Read a contract, refusing a version this build does not understand."""
        version = data.get("contract_version", CONTRACT_VERSION)
        if int(version) != CONTRACT_VERSION:
            raise ConnectorError(
                "the contract file was written by another version",
                code="OMNI-CON-070",
                context={"contract_version": version, "expected": CONTRACT_VERSION},
            )
        table = str(data.get("table", "")).strip()
        raw_columns = data.get("columns")
        if not table or not isinstance(raw_columns, list):
            raise ConnectorError(
                "a contract needs a table name and a column list",
                code="OMNI-CON-070",
                context={"table": table},
            )
        columns = tuple(
            ColumnContract.from_dict(entry) for entry in raw_columns if isinstance(entry, Mapping)
        )
        if len(columns) != len(raw_columns):
            raise ConnectorError(
                "a contract column is not a record",
                code="OMNI-CON-071",
                context={"table": table, "columns": len(raw_columns)},
            )
        return cls(table=table, columns=columns)


@dataclass(frozen=True, slots=True)
class DriftChange:
    """One difference between the contract and the source."""

    kind: str
    column: str
    expected: str
    found: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "kind": self.kind,
            "column": self.column,
            "expected": self.expected,
            "found": self.found,
        }

    def describe(self) -> str:
        """One line a person can read in a log or a review queue."""
        return f"{self.kind}: {self.column} (expected {self.expected}, found {self.found})"


@dataclass(frozen=True, slots=True)
class DriftReport:
    """Every difference found, and whether the shape still matches the contract."""

    table: str
    changes: tuple[DriftChange, ...] = ()

    @property
    def ok(self) -> bool:
        """True only when the source still matches the contract exactly."""
        return not self.changes

    def kinds(self) -> tuple[str, ...]:
        """The change kinds present, in the order they were found."""
        return tuple(change.kind for change in self.changes)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report and for the interface."""
        return {
            "table": self.table,
            "ok": self.ok,
            "changes": [change.to_dict() for change in self.changes],
        }

    def summary(self) -> str:
        """A short sentence naming the counts, for a status line."""
        if self.ok:
            return f"{self.table}: no drift"
        counts: dict[str, int] = {}
        for change in self.changes:
            counts[change.kind] = counts.get(change.kind, 0) + 1
        parts = [f"{count} {kind}" for kind, count in sorted(counts.items())]
        return f"{self.table}: " + ", ".join(parts)


def compare_contract(contract: TableContract, live: TableInfo) -> DriftReport:
    """Compare a reviewed contract with the table the source reports now."""
    changes: list[DriftChange] = []
    expected = {column.name: column for column in contract.columns}
    found = {column.name: column for column in live.columns}
    for name, column in expected.items():
        actual = found.get(name)
        if actual is None:
            changes.append(
                DriftChange(kind=REMOVED, column=name, expected=column.type_name, found="")
            )
            continue
        if actual.type_name != column.type_name:
            changes.append(
                DriftChange(
                    kind=TYPE_CHANGED,
                    column=name,
                    expected=column.type_name,
                    found=actual.type_name,
                )
            )
        if actual.nullable != column.nullable:
            changes.append(
                DriftChange(
                    kind=NULLABILITY_CHANGED,
                    column=name,
                    expected="nullable" if column.nullable else "not null",
                    found="nullable" if actual.nullable else "not null",
                )
            )
    for name, live_column in found.items():
        if name not in expected:
            changes.append(
                DriftChange(kind=ADDED, column=name, expected="", found=live_column.type_name)
            )
    return DriftReport(table=live.name or contract.table, changes=tuple(changes))


def header_drift(profile: ErpProfile, header: Sequence[str]) -> DriftReport:
    """Compare an export's header with the profile's column map.

    The profile is the contract here: every canonical field it maps must have its
    vendor header in the file, and every header the profile does not know is
    reported. That is the same information ``read_export`` already returns, stated
    as a report so a scheduled import can refuse a changed export instead of
    loading it.
    """
    known = {source.strip(): canonical for canonical, source in profile.columns.items()}
    present = [cell.strip() for cell in header]
    changes: list[DriftChange] = []
    for source, canonical in known.items():
        if source not in present:
            changes.append(DriftChange(kind=REMOVED, column=canonical, expected=source, found=""))
    for cell in present:
        if cell not in known:
            changes.append(DriftChange(kind=ADDED, column=cell, expected="", found=cell))
    return DriftReport(table=f"{profile.name}:header", changes=tuple(changes))


def save_contract(contract: TableContract, path: str | Path) -> Path:
    """Write a contract as canonical JSON so two saves of one shape are identical."""
    target = Path(path)
    payload = json.dumps(contract.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
    target.write_text(payload + "\n", encoding="utf-8")
    return target


def load_contract(path: str | Path) -> TableContract:
    """Read a contract file, reporting a file that is not one by name."""
    source = Path(path)
    if not source.is_file():
        raise ConnectorError(
            "the contract file does not exist",
            code="OMNI-CON-073",
            context={"path": str(source)},
        )
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ConnectorError(
            "the contract file is not JSON",
            code="OMNI-CON-073",
            context={"path": str(source), "reason": str(error)},
        ) from error
    if not isinstance(data, Mapping):
        raise ConnectorError(
            "the contract file is not a contract record",
            code="OMNI-CON-070",
            context={"path": str(source)},
        )
    return TableContract.from_dict(data)


def contracts_for(tables: Iterable[TableInfo]) -> tuple[TableContract, ...]:
    """Freeze several tables at once, for a source whose whole shape is reviewed."""
    return tuple(TableContract.from_table(table) for table in tables)
