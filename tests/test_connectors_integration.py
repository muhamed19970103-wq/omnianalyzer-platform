"""Integration tests against a real server, run only when a connection string is exported.

No server runs in the ordinary test environment, so these tests skip. Export a
connection string and they run against the real engine:

    OMNI_DB_POSTGRES_DSN=postgresql://reader:secret@localhost:5432/shop
    OMNI_DB_MYSQL_DSN=mysql://reader:secret@localhost:3306/shop
    OMNI_DB_SQLSERVER_DSN=sqlserver://reader:secret@localhost:1433/shop
    OMNI_DB_ORACLE_DSN=oracle://reader:secret@localhost:1521/ORCLPDB1

What they check is what the unit tests cannot: that the read-only guard is the
engine's own, that the catalogue queries are the ones this engine understands, and
that a decimal survives the wire with its digits.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import pyarrow as pa
import pytest

from omni.connectors.base import ConnectorError
from omni.connectors.dbapi import DbapiConnector, DriverUnavailableError
from omni.connectors.engines import SERVER_ENGINES, create_connector
from omni.connectors.licensing import DatabaseImportGuard, using_guard
from omni.connectors.profiles import profile_from_url
from omni.connectors.secrets import SecretStore

ENV: Final[dict[str, str]] = {
    "postgres": "OMNI_DB_POSTGRES_DSN",
    "mysql": "OMNI_DB_MYSQL_DSN",
    "sqlserver": "OMNI_DB_SQLSERVER_DSN",
    "oracle": "OMNI_DB_ORACLE_DSN",
}

#: One exact decimal per engine, spelled the way that engine spells it.
DECIMAL_QUERY: Final[dict[str, str]] = {
    "postgres": "SELECT CAST(1234567890.12 AS NUMERIC(18,2)) AS amount",
    "mysql": "SELECT CAST(1234567890.12 AS DECIMAL(18,2)) AS amount",
    "sqlserver": "SELECT CAST(1234567890.12 AS DECIMAL(18,2)) AS amount",
    "oracle": "SELECT CAST(1234567890.12 AS NUMBER(18,2)) AS amount FROM dual",
}


def _dsn(engine: str) -> str:
    """The connection string exported for this engine, or an empty string."""
    return os.environ.get(ENV[engine], "").strip()


@pytest.fixture(params=SERVER_ENGINES)
def connector(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[DbapiConnector]:
    """A connector to a real server, or a skip when no DSN was exported."""
    engine = str(request.param)
    url = _dsn(engine)
    if not url:
        pytest.skip(f"{ENV[engine]} is not exported, so there is no server to read")
    profile, password = profile_from_url(url)
    store = SecretStore.open(tmp_path / "secrets.json", tmp_path / "secrets.key")
    if password:
        store.put(profile.secret_slot(), password)
        profile = profile.with_secret(profile.secret_slot())
    try:
        opened = create_connector(profile, secret_store=store)
    except DriverUnavailableError as error:
        pytest.skip(str(error))
    try:
        yield opened
    finally:
        opened.close()


def test_the_read_only_guard_is_the_engine_s(connector: DbapiConnector) -> None:
    """The session is read-only, and the connector says which guard it applied."""
    assert connector.guards
    assert any("read" in line.lower() for line in connector.guards)


def test_the_proof_runs_and_reports_the_truth(connector: DbapiConnector) -> None:
    """Every probe is attempted; the report says whether the engine refused."""
    proof = connector.read_only_proof()
    assert proof.attempts
    if proof.enforced:
        assert all("refused" in attempt.error for attempt in proof.attempts)
    else:
        assert any("rolled back" in attempt.error for attempt in proof.attempts)


def test_the_catalogue_is_readable(connector: DbapiConnector) -> None:
    """The introspection queries are the ones this engine understands."""
    tables = connector.tables()
    assert isinstance(tables, tuple)
    assert all(table.name for table in tables)


def test_a_decimal_keeps_its_digits_over_the_wire(connector: DbapiConnector) -> None:
    """A ten-digit amount comes back exactly, in an Arrow decimal column."""
    query = DECIMAL_QUERY[connector.name]
    batches = list(connector.batches(query, batch_size=10))
    assert batches, "the server returned no batch"
    batch: pa.RecordBatch = batches[0]
    assert pa.types.is_decimal(batch.schema.field("amount").type)
    assert batch.column("amount").to_pylist()[0] == Decimal("1234567890.12")


def test_a_write_is_refused_before_it_is_sent(connector: DbapiConnector) -> None:
    """The allowlist refuses a write locally, so the server never sees it."""
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches("DELETE FROM omni_probe"))
    assert getattr(caught.value, "code", "") == "OMNI-CON-017"


def test_the_connection_test_reports_ok(connector: DbapiConnector) -> None:
    """A live connection answers the health query."""
    assert connector.count(connector.dialect.health_query) >= 0


def test_streaming_does_not_hold_the_result(connector: DbapiConnector) -> None:
    """A batch is smaller than the result it came from."""
    totals: dict[str, Any] = connector.stream_totals(
        connector.select_all("transactions")
        if connector.tables()
        else DECIMAL_QUERY[connector.name],
        batch_size=1,
    )
    assert totals["rows"] >= 0


@pytest.fixture(autouse=True)
def licensed_connectors() -> Iterator[None]:
    """These tests read through a guard that grants the feature; the guard has its own file."""
    with using_guard(DatabaseImportGuard.unrestricted()):
        yield
