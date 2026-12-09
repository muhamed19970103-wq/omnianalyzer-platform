"""The SQLite connector: reading, streaming, and the read-only proof."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_sql import build_database
from omni.connectors import ConnectorError, SqliteConnector
from omni.connectors.base import CONNECTORS, Registry


@pytest.fixture(scope="module")
def database(tmp_path_factory) -> Path:
    """A small generated database, built once for the module."""
    path = tmp_path_factory.mktemp("phase5-sql") / "small.sqlite"
    build_database(path, rows=2_000, batch=500)
    return path


@pytest.fixture
def connector(database):
    """An open connector on the generated database."""
    with SqliteConnector(database) as opened:
        yield opened


class TestInspection:
    """What the source says it holds."""

    def test_tables_and_counts(self, connector) -> None:
        """Every table is listed with its columns and row count."""
        tables = {table.name: table for table in connector.tables()}
        assert set(tables) == {"accounts", "omni_probe", "transactions"}
        assert tables["transactions"].row_count == 2_000
        assert [column.name for column in tables["transactions"].columns] == [
            "id",
            "account_id",
            "amount_cents",
            "booked_on",
            "memo",
        ]

    def test_missing_file_is_a_typed_error(self, tmp_path) -> None:
        """A path that does not exist is reported, not guessed at."""
        with pytest.raises(ConnectorError) as caught:
            SqliteConnector(tmp_path / "absent.sqlite")
        assert caught.value.code == "OMNI-CON-013"

    def test_query_only_guard_is_on(self, connector) -> None:
        """The engine itself reports the guard as enabled."""
        assert connector.query_only is True


class TestReading:
    """Rows come back in bounded batches."""

    def test_batches_cover_every_row(self, connector) -> None:
        """Four batches of five hundred cover two thousand rows."""
        batches = list(connector.batches("SELECT * FROM transactions", batch_size=500))
        assert len(batches) == 4
        assert sum(batch.num_rows for batch in batches) == 2_000
        assert batches[0].schema.names[0] == "id"

    def test_stream_totals_reports_the_run(self, connector) -> None:
        """The streaming summary counts rows, batches and the largest batch."""
        totals = connector.stream_totals(
            "SELECT id, amount_cents FROM transactions", batch_size=750
        )
        assert totals["rows"] == 2_000
        assert totals["batches"] == 3
        assert totals["largest_batch_bytes"] > 0

    def test_pushdown_is_measured(self, connector) -> None:
        """The database filters the rows itself and says so in the plan."""
        report = connector.pushdown("transactions", "booked_on = '2026-01-02'", column="booked_on")
        assert report.rows_in_source == 2_000
        assert 0 < report.rows_delivered < report.rows_in_source
        assert report.filtered_in_source == report.rows_in_source - report.rows_delivered
        assert any("INDEX" in line or "SEARCH" in line for line in report.plan)


class TestReadOnlyEnforcement:
    """Real write statements, and what the engine did with them."""

    def test_every_write_is_refused(self, connector) -> None:
        """All six statement kinds are refused by the engine."""
        proof = connector.read_only_proof()
        assert proof.enforced is True
        assert set(proof.kinds) == {"insert", "update", "delete", "create", "alter", "drop"}
        assert all("readonly" in attempt.error.lower() for attempt in proof.attempts)

    def test_the_data_is_untouched_after_the_attempts(self, connector) -> None:
        """The probe row is still there and still one row."""
        connector.read_only_proof()
        assert connector.count("SELECT * FROM omni_probe") == 1

    def test_non_select_is_refused_before_it_reaches_the_engine(self, connector) -> None:
        """The connector refuses anything that is not a read statement."""
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("DELETE FROM transactions"))
        assert caught.value.code == "OMNI-CON-017"

    def test_two_statements_are_refused(self, connector) -> None:
        """A second statement in one call is refused."""
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("SELECT 1; SELECT 2"))
        assert caught.value.code == "OMNI-CON-016"

    def test_zero_batch_size_is_refused(self, connector) -> None:
        """A batch size of zero would hang the reader, so it is rejected."""
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("SELECT 1", batch_size=0))
        assert caught.value.code == "OMNI-CON-018"

    def test_writes_are_refused_on_a_plain_connection_too(self, database) -> None:
        """Even without the connector, the file itself is opened read-only."""
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        try:
            with pytest.raises(sqlite3.OperationalError):
                connection.execute("DELETE FROM transactions")
        finally:
            connection.close()


class TestRegistry:
    """The plugin interface."""

    def test_sqlite_is_registered(self) -> None:
        """The built-in connector is reachable by name."""
        assert "sqlite" in CONNECTORS.names()

    def test_create_by_name(self, database) -> None:
        """A connector can be built from its name and options."""
        connector = CONNECTORS.create("sqlite", path=database)
        try:
            assert connector.query_only is True
        finally:
            connector.close()

    def test_unknown_name_is_a_typed_error(self) -> None:
        """An unknown connector name lists what is known."""
        with pytest.raises(ConnectorError) as caught:
            CONNECTORS.create("nope")
        assert caught.value.code == "OMNI-CON-012"
        assert "sqlite" in caught.value.context["known"]

    def test_duplicate_registration_is_refused(self) -> None:
        """Two connectors cannot share a name."""
        registry = Registry()

        @registry.register("demo")
        def _first(**_options: object) -> object:
            """First."""
            return object()

        with pytest.raises(ConnectorError) as caught:

            @registry.register("demo")
            def _second(**_options: object) -> object:
                """Second."""
                return object()

        assert caught.value.code == "OMNI-CON-011"
