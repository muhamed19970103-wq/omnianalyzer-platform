"""Schema drift: a reviewed contract against the source as it is now."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_sql import build_database
from omni.connectors import ConnectorError, SqliteConnector
from omni.connectors.base import ColumnInfo, TableInfo
from omni.connectors.drift import (
    ADDED,
    NULLABILITY_CHANGED,
    REMOVED,
    TYPE_CHANGED,
    ColumnContract,
    TableContract,
    compare_contract,
    contracts_for,
    header_drift,
    load_contract,
    save_contract,
)
from omni.connectors.erp import get_adapter


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A generated database whose shape the tests freeze and then change."""
    path = tmp_path_factory.mktemp("drift") / "books.sqlite"
    build_database(path, rows=100, batch=50)
    return path


def live_table(path: Path, name: str = "transactions") -> TableInfo:
    """Read one table's shape through the connector, as an import would."""
    with SqliteConnector(path) as connector:
        tables = {table.name: table for table in connector.tables()}
    return tables[name]


class TestContract:
    """A contract is the shape an import was reviewed against."""

    def test_a_contract_is_frozen_from_the_live_table(self, database: Path) -> None:
        """Freezing a table keeps its columns, types and nullability."""
        contract = TableContract.from_table(live_table(database))
        assert contract.table == "transactions"
        assert [column.name for column in contract.columns] == [
            "id",
            "account_id",
            "amount_cents",
            "booked_on",
            "memo",
        ]
        assert contract.columns[0].type_name

    def test_saving_twice_writes_the_same_bytes(self, database: Path, tmp_path: Path) -> None:
        """A contract file is canonical, so an unchanged shape does not churn."""
        contract = TableContract.from_table(live_table(database))
        first = save_contract(contract, tmp_path / "a.json").read_bytes()
        second = save_contract(contract, tmp_path / "b.json").read_bytes()
        assert first == second

    def test_a_saved_contract_loads_back_identical(self, database: Path, tmp_path: Path) -> None:
        """The file is the contract; a round trip loses nothing."""
        contract = TableContract.from_table(live_table(database))
        path = save_contract(contract, tmp_path / "contract.json")
        assert load_contract(path) == contract

    def test_a_contract_from_another_version_is_refused(self, tmp_path: Path) -> None:
        """A file this build cannot read is named instead of half-understood."""
        path = tmp_path / "future.json"
        path.write_text(
            json.dumps({"contract_version": 99, "table": "t", "columns": []}), encoding="utf-8"
        )
        with pytest.raises(ConnectorError) as caught:
            load_contract(path)
        assert caught.value.code == "OMNI-CON-070"

    def test_a_file_that_is_not_a_contract_is_refused(self, tmp_path: Path) -> None:
        """Garbage is reported as garbage, not as drift."""
        path = tmp_path / "garbage.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ConnectorError) as caught:
            load_contract(path)
        assert caught.value.code == "OMNI-CON-073"

    def test_a_column_without_a_type_is_refused(self) -> None:
        """A contract column has to say what type it expects."""
        with pytest.raises(ConnectorError) as caught:
            ColumnContract.from_dict({"name": "memo"})
        assert caught.value.code == "OMNI-CON-071"

    def test_several_tables_freeze_together(self, database: Path) -> None:
        """A source whose whole shape was reviewed freezes every table at once."""
        with SqliteConnector(database) as connector:
            contracts = contracts_for(connector.tables())
        assert {contract.table for contract in contracts} == {
            "accounts",
            "omni_probe",
            "transactions",
        }


class TestComparison:
    """Every difference is reported by name and kind."""

    def test_an_unchanged_table_has_no_drift(self, database: Path) -> None:
        """The same shape compares clean, and the report says so."""
        live = live_table(database)
        report = compare_contract(TableContract.from_table(live), live)
        assert report.ok
        assert report.changes == ()
        assert report.summary() == "transactions: no drift"

    def test_a_column_added_to_the_source_is_reported(self, database: Path, tmp_path: Path) -> None:
        """A real ALTER TABLE on the database shows up as one added column."""
        path = tmp_path / "grown.sqlite"
        path.write_bytes(database.read_bytes())
        contract = TableContract.from_table(live_table(path))
        with sqlite3.connect(path) as raw:
            raw.execute("ALTER TABLE transactions ADD COLUMN cost_center TEXT")
        report = compare_contract(contract, live_table(path))
        assert not report.ok
        assert [change.column for change in report.changes] == ["cost_center"]
        assert report.changes[0].kind == ADDED
        assert "1 added" in report.summary()

    def test_a_column_removed_from_the_source_is_reported(self, database: Path) -> None:
        """A column the contract expects and the source no longer has is named."""
        live = live_table(database)
        reviewed = tuple(
            ColumnContract(name=column.name, type_name=column.type_name, nullable=column.nullable)
            for column in live.columns
        )
        contract = TableContract(
            table="transactions",
            columns=(*reviewed, ColumnContract(name="vat_code", type_name="TEXT")),
        )
        report = compare_contract(contract, live)
        assert [change.kind for change in report.changes] == [REMOVED]
        assert report.changes[0].column == "vat_code"

    def test_a_changed_type_is_reported_with_both_types(self) -> None:
        """A date column that became a timestamp is not silently accepted."""
        contract = TableContract(
            table="t", columns=(ColumnContract(name="booked_on", type_name="DATE"),)
        )
        live = TableInfo(name="t", columns=(ColumnInfo(name="booked_on", type_name="TIMESTAMP"),))
        report = compare_contract(contract, live)
        assert report.changes[0].kind == TYPE_CHANGED
        assert report.changes[0].expected == "DATE"
        assert report.changes[0].found == "TIMESTAMP"

    def test_a_nullability_change_is_reported(self) -> None:
        """A column that stopped accepting nulls changes what an import may send."""
        contract = TableContract(
            table="t",
            columns=(ColumnContract(name="memo", type_name="TEXT", nullable=True),),
        )
        live = TableInfo(
            name="t", columns=(ColumnInfo(name="memo", type_name="TEXT", nullable=False),)
        )
        report = compare_contract(contract, live)
        assert report.changes[0].kind == NULLABILITY_CHANGED
        assert report.changes[0].expected == "nullable"
        assert report.changes[0].found == "not null"

    def test_the_report_serialises_for_the_interface(self) -> None:
        """A report is data, so the screen can show it without re-deriving it."""
        contract = TableContract(table="t", columns=(ColumnContract(name="a", type_name="INT"),))
        live = TableInfo(name="t", columns=())
        payload = compare_contract(contract, live).to_dict()
        assert payload["ok"] is False
        assert payload["changes"] == [
            {"kind": REMOVED, "column": "a", "expected": "INT", "found": ""}
        ]


class TestHeaderDrift:
    """An ERP export header is the first contract an adapter sees."""

    def test_a_matching_header_has_no_drift(self) -> None:
        """The shipped SAP profile against its own header is clean."""
        profile = get_adapter("sap-alv")
        header = list(profile.columns.values())
        assert header_drift(profile, header).ok

    def test_a_missing_and_an_extra_column_are_both_reported(self) -> None:
        """A renamed header costs a field; a new one is extra. Both are named."""
        profile = get_adapter("sap-alv")
        header = [source for source in profile.columns.values() if source != "Haben"]
        header.append("Kostenstelle")
        report = header_drift(profile, header)
        assert [change.kind for change in report.changes] == [REMOVED, ADDED]
        assert report.changes[0].column == "credit"
        assert report.changes[1].column == "Kostenstelle"
        assert report.table == "sap-alv:header"
