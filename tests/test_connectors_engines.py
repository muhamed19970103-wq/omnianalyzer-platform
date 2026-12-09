"""The four server connectors against a fake driver: reading, typing, and the proof.

Every test here drives the real connector code. What is fake is the driver: a
connection object that answers like a server, refuses writes the way its engine
refuses them, and records what it was asked. That is the only way to test four
engines on a machine that runs none of them.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeColumn, FakeDriver, FakeError, FakeServer, FakeTable
from omni.connectors.base import CONNECTORS, ConnectorError
from omni.connectors.dbapi import (
    DbapiConnector,
    DriverSpec,
    DriverUnavailableError,
    import_driver,
    quote_identifier,
)
from omni.connectors.engines import (
    DIALECTS,
    SERVER_ENGINES,
    check_connection,
    create_connector,
    driver_status,
)
from omni.connectors.licensing import DatabaseImportGuard, using_guard
from omni.connectors.profiles import ConnectionProfile
from omni.connectors.secrets import SecretStore

SLOT = "db:postgres:reader@db.example/shop"

PROFILES: dict[str, dict[str, Any]] = {
    "postgres": {"host": "db.example", "database": "shop", "user": "reader"},
    "mysql": {"host": "db.example", "database": "shop", "user": "reader"},
    "sqlserver": {"host": "db.example", "database": "shop", "user": "reader"},
    "oracle": {"host": "db.example", "database": "ORCL", "user": "reader", "schema": "SHOP"},
}


def transaction_table(engine: str) -> FakeTable:
    """One table per engine, using that engine's own type names and codes."""
    if engine == "postgres":
        columns = [
            FakeColumn("id", "23", [1, 2, 3], type_name="integer"),
            FakeColumn(
                "amount",
                "1700",
                [Decimal("1234567890.12"), None, Decimal("0.10")],
                precision=18,
                scale=2,
                type_name="numeric",
            ),
            FakeColumn("booked_on", "1082", [dt.date(2026, 1, 2)] * 3, type_name="date"),
            FakeColumn(
                "booked_at",
                "1184",
                [dt.datetime(2026, 1, 2, 10, 30, tzinfo=dt.UTC)] * 3,
                type_name="timestamp with time zone",
            ),
            FakeColumn("memo", "25", ["a", None, "c"], type_name="text"),
            FakeColumn("flag", "16", [True, False, True], type_name="boolean"),
        ]
        return FakeTable(name="transactions", columns=columns, schema="public")
    if engine == "mysql":
        columns = [
            FakeColumn("id", 3, [1, 2, 3], type_name="int"),
            FakeColumn(
                "amount",
                246,
                [Decimal("1234567890.12"), None, Decimal("0.10")],
                precision=18,
                scale=2,
                type_name="decimal(18,2)",
            ),
            FakeColumn("booked_on", 10, [dt.date(2026, 1, 2)] * 3, type_name="date"),
            FakeColumn(
                "booked_at",
                12,
                [dt.datetime.fromisoformat("2026-01-02T10:30:00")] * 3,
                type_name="datetime",
            ),
            FakeColumn("memo", 253, ["a", None, "c"], type_name="varchar(20)"),
            FakeColumn("flag", 1, [True, False, True], type_name="tinyint(1)"),
        ]
        return FakeTable(name="transactions", columns=columns, schema="shop")
    if engine == "sqlserver":
        columns = [
            FakeColumn("id", int, [1, 2, 3], type_name="int"),
            FakeColumn(
                "amount",
                Decimal,
                [Decimal("1234567890.12"), None, Decimal("0.10")],
                precision=18,
                scale=2,
                type_name="decimal",
            ),
            FakeColumn("booked_on", dt.date, [dt.date(2026, 1, 2)] * 3, type_name="date"),
            FakeColumn(
                "booked_at",
                dt.datetime,
                [dt.datetime.fromisoformat("2026-01-02T10:30:00")] * 3,
                type_name="datetime2",
            ),
            FakeColumn("memo", str, ["a", None, "c"], type_name="nvarchar"),
            FakeColumn("flag", bool, [True, False, True], type_name="bit"),
        ]
        return FakeTable(name="transactions", columns=columns, schema="dbo")
    columns = [
        FakeColumn("id", "DB_TYPE_NUMBER", [1, 2, 3], type_name="NUMBER(10,0)"),
        FakeColumn(
            "amount",
            "DB_TYPE_NUMBER",
            [Decimal("1234567890.12"), None, Decimal("0.10")],
            precision=18,
            scale=2,
            type_name="NUMBER(18,2)",
        ),
        FakeColumn(
            "booked_on",
            "DB_TYPE_DATE",
            [dt.datetime.fromisoformat("2026-01-02T00:00:00")] * 3,
            type_name="DATE",
        ),
        FakeColumn(
            "booked_at",
            "DB_TYPE_TIMESTAMP_TZ",
            [dt.datetime(2026, 1, 2, 10, 30, tzinfo=dt.UTC)] * 3,
            type_name="TIMESTAMP WITH TIME ZONE",
        ),
        FakeColumn("memo", "DB_TYPE_VARCHAR", ["a", None, "c"], type_name="VARCHAR2"),
    ]
    return FakeTable(name="transactions", columns=columns, schema="SHOP")


def build(engine: str, *, read_only: bool = True, permission_denied: bool = False) -> Any:
    """A connector, its fake driver, and the server behind both."""
    server = FakeServer(
        engine=engine,
        tables=[transaction_table(engine)],
        read_only=read_only,
        permission_denied=permission_denied,
    )
    driver = FakeDriver(engine, server=server)
    profile = ConnectionProfile(engine=engine, **PROFILES[engine])
    connector = DbapiConnector(profile=profile, dialect=DIALECTS[engine], driver=driver)
    return connector, driver, server


@pytest.fixture(params=SERVER_ENGINES)
def engine(request: pytest.FixtureRequest) -> str:
    """Every server engine, once."""
    return str(request.param)


class TestRegistration:
    """The plugin registry and the engine table."""

    def test_every_server_engine_is_registered(self) -> None:
        """Each engine is reachable by name, beside sqlite."""
        names = CONNECTORS.names()
        assert set(SERVER_ENGINES) == {"postgres", "mysql", "sqlserver", "oracle"}
        assert set(SERVER_ENGINES) <= set(names)
        assert "sqlite" in names

    def test_create_by_name(self, engine: str) -> None:
        """A connector is built from its name and a profile."""
        connector, _driver, _server = build(engine)
        created = CONNECTORS.create(engine, profile=connector.profile, driver=_driver)
        try:
            assert created.name == engine
        finally:
            created.close()

    def test_create_connector_rejects_a_file_engine(self) -> None:
        """A sqlite profile is not a server profile."""
        profile = ConnectionProfile(engine="sqlite", database="/tmp/x.sqlite")
        with pytest.raises(ConnectorError) as caught:
            create_connector(profile)
        assert getattr(caught.value, "code", "") == "OMNI-CON-040"

    def test_engine_mismatch_is_refused(self) -> None:
        """A postgres profile cannot be opened with the mysql dialect."""
        profile = ConnectionProfile(engine="postgres", host="h", database="d", user="u")
        with pytest.raises(ConnectorError) as caught:
            DbapiConnector(profile=profile, dialect=DIALECTS["mysql"], driver=FakeDriver("mysql"))
        assert getattr(caught.value, "code", "") == "OMNI-CON-038"

    def test_driver_status_lists_four_engines(self) -> None:
        """The connection screen can ask which drivers exist on this machine."""
        statuses = {status.engine: status for status in driver_status()}
        assert set(statuses) == set(SERVER_ENGINES)
        assert all(status.install.startswith("pip install") for status in statuses.values())


class TestMissingDriver:
    """A driver that is not installed is a sentence, not a traceback."""

    def test_import_driver_speaks_arabic_and_names_the_command(self) -> None:
        """The error says which package is missing and how to install it."""
        spec = DriverSpec(
            engine="demo",
            modules=("omni_absent_driver_xyz",),
            install="pip install omni-demo-driver",
            paramstyle="qmark",
        )
        with pytest.raises(DriverUnavailableError) as caught:
            import_driver(spec)
        message = str(caught.value)
        assert "غير مثبّت" in message
        assert "pip install omni-demo-driver" in message
        assert caught.value.code == "OMNI-CON-030"
        assert caught.value.install == "pip install omni-demo-driver"

    def test_opening_without_the_driver_is_the_same_error(self) -> None:
        """A connector opened on a machine without the package reports it the same way."""
        spec = DriverSpec(
            engine="postgres",
            modules=("omni_absent_driver_xyz",),
            install="pip install omni-demo-driver",
            paramstyle="pyformat",
        )
        dialect = dataclasses.replace(DIALECTS["postgres"], spec=spec)
        profile = ConnectionProfile(engine="postgres", host="h", database="d")
        with pytest.raises(DriverUnavailableError):
            DbapiConnector(profile=profile, dialect=dialect)


class TestGuards:
    """The read-only guard, and what the connector says it applied."""

    def test_a_guard_is_reported_for_every_engine(self, engine: str) -> None:
        """Opening a connector reports the guard it put on."""
        connector, _driver, _server = build(engine)
        assert connector.guards
        assert all(isinstance(line, str) and line for line in connector.guards)

    def test_postgres_reads_the_setting_back(self) -> None:
        """PostgreSQL's guard is confirmed by the server, not assumed."""
        connector, _driver, _server = build("postgres")
        assert any("read back from the server" in line for line in connector.guards)

    def test_mysql_reads_the_setting_back(self) -> None:
        """MySQL's guard is confirmed the same way."""
        connector, _driver, _server = build("mysql")
        assert any("read back from the server" in line for line in connector.guards)

    def test_a_server_that_refuses_the_setting_stops_the_connector(self) -> None:
        """A server that answers 'off' is a typed error, not a silent read-write session."""
        server = FakeServer(
            engine="postgres", tables=[transaction_table("postgres")], readback="off"
        )
        driver = FakeDriver("postgres", server=server)
        profile = ConnectionProfile(engine="postgres", **PROFILES["postgres"])
        with pytest.raises(ConnectorError) as caught:
            DbapiConnector(profile=profile, dialect=DIALECTS["postgres"], driver=driver)
        assert getattr(caught.value, "code", "") == "OMNI-CON-061"

    def test_sqlserver_says_it_has_no_engine_guard(self) -> None:
        """SQL Server is told plainly that the guard is not the engine's."""
        connector, _driver, _server = build("sqlserver")
        assert any("no engine-level read-only session" in line for line in connector.guards)


class TestInspection:
    """What the connector reports about the catalogue."""

    def test_tables_lists_columns_and_schema(self, engine: str) -> None:
        """The table, its columns and its schema come back."""
        connector, _driver, _server = build(engine)
        tables = connector.tables()
        assert len(tables) == 1
        assert tables[0].name == "transactions"
        assert tables[0].schema
        assert [column.name for column in tables[0].columns][:2] == ["id", "amount"]

    def test_row_count_is_none_unless_asked_for(self, engine: str) -> None:
        """An uncounted table reports None instead of a catalogue estimate."""
        connector, _driver, _server = build(engine)
        assert connector.tables()[0].row_count is None

    def test_row_count_is_exact_when_asked_for(self, engine: str) -> None:
        """Counting is a real COUNT(*), and it is only run when asked."""
        connector, _driver, _server = build(engine)
        assert connector.tables(count_rows=True)[0].row_count == 3

    def test_describe_reports_the_typed_columns(self, engine: str) -> None:
        """A described query names its columns and their value kinds."""
        connector, _driver, _server = build(engine)
        described = connector.describe("SELECT id, amount FROM transactions")
        assert [column.name for column in described] == ["id", "amount"]
        assert described[1].type_name == "decimal"


class TestReading:
    """Batches, types and the values inside them."""

    def test_batches_are_bounded(self, engine: str) -> None:
        """Three rows read two at a time arrive as 2 then 1."""
        connector, _driver, _server = build(engine)
        batches = list(connector.batches("SELECT * FROM transactions", batch_size=2))
        assert [batch.num_rows for batch in batches] == [2, 1]

    def test_decimal_column_is_an_arrow_decimal(self, engine: str) -> None:
        """Money is stored as a decimal with its declared shape, never a float."""
        connector, _driver, _server = build(engine)
        batch = next(iter(connector.batches("SELECT amount FROM transactions")))
        assert pa.types.is_decimal(batch.schema.field("amount").type)
        assert batch.schema.field("amount").type.precision == 18
        assert batch.schema.field("amount").type.scale == 2

    def test_decimal_value_is_exact(self, engine: str) -> None:
        """A twelve-digit amount survives the round trip to the last piastre."""
        connector, _driver, _server = build(engine)
        batch = next(iter(connector.batches("SELECT amount FROM transactions")))
        assert batch.column("amount").to_pylist()[0] == Decimal("1234567890.12")

    def test_null_is_a_null(self, engine: str) -> None:
        """A NULL is null in the batch, not a zero and not a string."""
        connector, _driver, _server = build(engine)
        batch = next(iter(connector.batches("SELECT amount FROM transactions")))
        assert batch.column("amount").to_pylist()[1] is None
        assert batch.column("amount").null_count == 1

    def test_timestamp_with_timezone_is_utc(self) -> None:
        """A timestamptz column arrives as an instant in UTC."""
        connector, _driver, _server = build("postgres")
        batch = next(iter(connector.batches("SELECT booked_at FROM transactions")))
        assert str(batch.schema.field("booked_at").type) == "timestamp[us, tz=UTC]"

    def test_date_and_text_and_boolean(self) -> None:
        """The other kinds land in the Arrow type their kind names."""
        connector, _driver, _server = build("postgres")
        batch = next(iter(connector.batches("SELECT booked_on, memo, flag FROM transactions")))
        assert str(batch.schema.field("booked_on").type) == "date32[day]"
        assert str(batch.schema.field("memo").type) == "string"
        assert str(batch.schema.field("flag").type) == "bool"

    def test_oracle_date_becomes_a_timestamp(self) -> None:
        """Oracle's DATE carries a time, so it is read as a timestamp."""
        connector, _driver, _server = build("oracle")
        batch = next(iter(connector.batches("SELECT booked_on FROM transactions")))
        assert pa.types.is_timestamp(batch.schema.field("booked_on").type)

    def test_stream_totals_counts_what_was_read(self, engine: str) -> None:
        """The streaming summary reports rows and batches."""
        connector, _driver, _server = build(engine)
        totals = connector.stream_totals("SELECT * FROM transactions", batch_size=2)
        assert totals["rows"] == 3
        assert totals["batches"] == 2
        assert totals["largest_batch_bytes"] > 0

    def test_count_does_not_materialise_the_rows(self, engine: str) -> None:
        """A count wraps the query in COUNT(*)."""
        connector, _driver, _server = build(engine)
        assert connector.count("SELECT * FROM transactions") == 3

    def test_pushdown_reports_the_plan(self, engine: str) -> None:
        """The plan line is part of the report, not a claim."""
        connector, _driver, _server = build(engine)
        report = connector.pushdown("transactions", "id = 1", column="id")
        assert report.rows_in_source == 3
        assert report.rows_delivered == 3
        assert report.plan


class TestStatementRules:
    """The allowlist that runs before any statement reaches a server."""

    def test_a_write_is_refused_before_it_is_sent(self, engine: str) -> None:
        """A DELETE never reaches the server."""
        connector, _driver, fake_server = build(engine)
        before = len(fake_server.unsupported)
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("DELETE FROM transactions"))
        assert getattr(caught.value, "code", "") == "OMNI-CON-017"
        assert len(fake_server.unsupported) == before

    def test_two_statements_are_refused(self, engine: str) -> None:
        """A second statement after a semicolon is refused."""
        connector, _driver, _server = build(engine)
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("SELECT 1; DROP TABLE transactions"))
        assert getattr(caught.value, "code", "") == "OMNI-CON-016"

    def test_zero_batch_size_is_refused(self, engine: str) -> None:
        """A batch size of zero would hang the reader."""
        connector, _driver, _server = build(engine)
        with pytest.raises(ConnectorError) as caught:
            list(connector.batches("SELECT 1", batch_size=0))
        assert getattr(caught.value, "code", "") == "OMNI-CON-018"

    def test_parameters_are_sent_beside_the_statement(self, engine: str) -> None:
        """A value travels as a parameter, never inside the SQL text."""
        connector, _driver, _server = build(engine)
        placeholder = connector.placeholders(1)
        statement = f"SELECT * FROM transactions WHERE id = {placeholder}"
        list(connector.batches(statement, params=[1]))
        last_sql, last_params = connector.connection.statements[-1]
        assert last_sql == statement
        assert tuple(last_params) == (1,)

    def test_placeholders_match_the_driver_style(self) -> None:
        """qmark, pyformat and named drivers each get their own placeholder."""
        assert DIALECTS["postgres"].spec.placeholders(2) == "%s, %s"
        assert DIALECTS["mysql"].spec.placeholders(2) == "%s, %s"
        assert DIALECTS["sqlserver"].spec.placeholders(2) == "?, ?"
        assert DIALECTS["oracle"].spec.placeholders(2) == ":1, :2"

    def test_select_all_quotes_identifiers_only(self) -> None:
        """A generated SELECT holds quoted names and no values."""
        connector, _driver, _server = build("postgres")
        assert connector.select_all("transactions", schema="public", columns=["id", "amount"]) == (
            'SELECT "id", "amount" FROM "public"."transactions"'
        )

    def test_mysql_quotes_with_backticks(self) -> None:
        """Each engine's own quote character is used."""
        connector, _driver, _server = build("mysql")
        assert connector.select_all("transactions", columns=["id"]) == (
            "SELECT `id` FROM `transactions`"
        )

    def test_identifier_quoting_refuses_an_injection_attempt(self) -> None:
        """A quote inside a name is doubled, so it stays one identifier."""
        assert quote_identifier('we"ird') == '"we""ird"'
        assert quote_identifier("a.b") == '"a"."b"'
        with pytest.raises(ConnectorError) as caught:
            quote_identifier("a.b.c")
        assert getattr(caught.value, "code", "") == "OMNI-CON-036"


class TestReadOnlyProof:
    """Real write statements, and the engine's own answer."""

    @pytest.mark.parametrize("engine_name", ["postgres", "mysql", "oracle"])
    def test_engines_that_refuse_are_proven(self, engine_name: str) -> None:
        """PostgreSQL, MySQL and Oracle refuse every probe inside the guard."""
        connector, _driver, _server = build(engine_name)
        proof = connector.read_only_proof()
        assert proof.enforced is True
        assert set(proof.kinds) >= {"insert", "update", "delete"}
        assert all("refused" in attempt.error for attempt in proof.attempts)

    def test_postgres_probes_the_ddl_kinds_too(self) -> None:
        """PostgreSQL rolls DDL back with the transaction, so it is probed."""
        connector, _driver, _server = build("postgres")
        proof = connector.read_only_proof()
        assert set(proof.kinds) == {"insert", "update", "delete", "create", "alter", "drop"}

    def test_sqlserver_records_a_write_it_could_not_refuse(self) -> None:
        """A login that can write is reported as unproven, not as safe."""
        connector, _driver, _server = build("sqlserver", read_only=False)
        proof = connector.read_only_proof()
        assert proof.enforced is False
        assert any("accepted and then rolled back" in attempt.error for attempt in proof.attempts)

    def test_sqlserver_with_a_reader_login_is_proven(self) -> None:
        """A permission refusal is engine-level enforcement, so it counts."""
        connector, _driver, _server = build("sqlserver", permission_denied=True)
        proof = connector.read_only_proof()
        assert proof.enforced is True
        assert all("permission" in attempt.error for attempt in proof.attempts)

    def test_a_refusal_for_another_reason_is_not_proof(self) -> None:
        """A statement that failed for an unrelated reason proves nothing."""

        class OtherFailure(FakeServer):
            def write_refused(self, _statement: str) -> FakeError:
                return FakeError("Invalid column name 'omni'")

        server = OtherFailure(
            engine="sqlserver", tables=[transaction_table("sqlserver")], read_only=False
        )
        driver = FakeDriver("sqlserver", server=server)
        profile = ConnectionProfile(engine="sqlserver", **PROFILES["sqlserver"])
        connector = DbapiConnector(profile=profile, dialect=DIALECTS["sqlserver"], driver=driver)
        proof = connector.read_only_proof()
        assert proof.enforced is False
        assert all("not by a read-only guard" in attempt.error for attempt in proof.attempts)

    def test_every_probe_is_rolled_back(self, engine: str) -> None:
        """A probe leaves the transaction as it found it."""
        connector, _driver, _server = build(engine)
        connection = connector.connection
        connector.read_only_proof()
        assert connection.rollbacks >= 1

    def test_a_probe_needs_a_table(self) -> None:
        """With nothing to write against, the connector says so."""
        server = FakeServer(engine="postgres", tables=[])
        driver = FakeDriver("postgres", server=server)
        profile = ConnectionProfile(engine="postgres", **PROFILES["postgres"])
        connector = DbapiConnector(profile=profile, dialect=DIALECTS["postgres"], driver=driver)
        with pytest.raises(ConnectorError) as caught:
            connector.read_only_proof()
        assert getattr(caught.value, "code", "") == "OMNI-CON-019"


class TestConnection:
    """How a profile becomes an open connection."""

    def test_postgres_gets_the_profile_and_the_password(self, tmp_path: Path) -> None:
        """The driver receives the settings and the secret, never a password in a URL."""
        store = SecretStore.open(tmp_path / "secrets.json", tmp_path / "key.json")
        profile = ConnectionProfile(
            engine="postgres",
            host="db.example",
            database="shop",
            user="reader",
            secret_ref=SLOT,
        )
        store.put(profile.secret_ref, "s3cret")
        driver = FakeDriver("postgres", server=FakeServer(engine="postgres"))
        connector = DbapiConnector(
            profile=profile, dialect=DIALECTS["postgres"], driver=driver, secret_store=store
        )
        try:
            call = driver.connect_calls[0]
            assert call["password"] == "s3cret"  # noqa: S105 - the test secret
            assert call["host"] == "db.example"
            assert call["dbname"] == "shop"
            assert call["port"] == 5432
            assert "password" not in profile.to_dict()
        finally:
            connector.close()

    def test_a_refused_connection_is_a_typed_error_without_the_password(self) -> None:
        """A driver that cannot connect produces one sentence, and no credential."""

        class FailingDriver(FakeDriver):
            def connect(self, *_args: Any, **_kwargs: Any) -> Any:
                raise FakeError("could not translate host name")

        driver = FailingDriver("postgres")
        profile = ConnectionProfile(engine="postgres", host="db.example", database="shop")
        with pytest.raises(ConnectorError) as caught:
            DbapiConnector(profile=profile, dialect=DIALECTS["postgres"], driver=driver)
        assert getattr(caught.value, "code", "") == "OMNI-CON-031"
        assert "تعذّر الاتصال" in str(caught.value)
        assert "could not translate host name" in str(caught.value)

    def test_sqlserver_builds_an_odbc_string(self) -> None:
        """The driver is given a connection string, built with the ODBC driver here."""
        driver = FakeDriver("sqlserver", server=FakeServer(engine="sqlserver"))
        profile = ConnectionProfile(
            engine="sqlserver",
            host="db.example",
            database="shop",
            user="reader",
            port=1444,
            secret_ref="",
        )
        connector = DbapiConnector(profile=profile, dialect=DIALECTS["sqlserver"], driver=driver)
        try:
            connection_string = driver.connect_calls[0]["args"][0]
            assert "DRIVER={ODBC Driver 18 for SQL Server}" in connection_string
            assert "SERVER=db.example,1444" in connection_string
            assert "DATABASE=shop" in connection_string
            assert "TrustServerCertificate=yes" in connection_string
        finally:
            connector.close()

    def test_oracle_uses_a_service_name_dsn(self) -> None:
        """Thin mode takes host:port/service, not a TNS alias."""
        driver = FakeDriver("oracle", server=FakeServer(engine="oracle"))
        profile = ConnectionProfile(
            engine="oracle",
            host="ora.example",
            database="ORCLPDB1",
            user="reader",
            port=1522,
        )
        connector = DbapiConnector(profile=profile, dialect=DIALECTS["oracle"], driver=driver)
        try:
            assert driver.connect_calls[0]["dsn"] == "ora.example:1522/ORCLPDB1"
            assert driver.connect_calls[0]["tcp_connect_timeout"] == 10.0
        finally:
            connector.close()

    def test_check_connection_reports_success(self) -> None:
        """The connection test returns a value the screen can show."""
        driver = FakeDriver("postgres", server=FakeServer(engine="postgres"))
        profile = ConnectionProfile(engine="postgres", **PROFILES["postgres"])
        result = check_connection(profile, driver=driver)
        assert result.ok is True
        assert result.server_version == "16.4 (fake)"
        assert result.guards
        assert result.elapsed_ms >= 0

    def test_check_connection_reports_the_reason_it_failed(self) -> None:
        """A failed test says why, in the same value shape."""

        class FailingDriver(FakeDriver):
            def connect(self, *_args: Any, **_kwargs: Any) -> Any:
                raise FakeError("password authentication failed")

        profile = ConnectionProfile(engine="postgres", **PROFILES["postgres"])
        result = check_connection(profile, driver=FailingDriver("postgres"))
        assert result.ok is False
        assert "password authentication failed" in result.error

    def test_close_is_idempotent(self, engine: str) -> None:
        """Closing twice is not an error."""
        connector, _driver, _server = build(engine)
        connector.close()
        connector.close()


@pytest.fixture(autouse=True)
def licensed_connectors() -> Iterator[None]:
    """These tests read through a guard that grants the feature; the guard has its own file."""
    with using_guard(DatabaseImportGuard.unrestricted()):
        yield
