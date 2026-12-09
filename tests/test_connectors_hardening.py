"""The connector's own guards: injection, writing statements, leaked passwords, SQL Server."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeDriver, FakeError, FakeServer
from omni.connectors.base import ConnectorError
from omni.connectors.dbapi import scrub
from omni.connectors.engines import SERVER_ENGINES, check_connection
from omni.connectors.licensing import DatabaseImportGuard, using_guard
from omni.connectors.profiles import ConnectionProfile
from test_connectors_engines import PROFILES, build, transaction_table


@pytest.mark.parametrize("engine", SERVER_ENGINES)
@pytest.mark.parametrize(
    "query",
    [
        "SELECT * INTO backup FROM transactions",
        "SELECT * FROM transactions FOR UPDATE",
        "INSERT INTO transactions VALUES (1) RETURNING id",
        "EXPLAIN ANALYZE SELECT * FROM transactions",
        "WITH x AS (DELETE FROM transactions RETURNING *) SELECT * FROM x",
        "WITH x AS (UPDATE transactions SET id = 1 RETURNING *) SELECT * FROM x",
        "SELECT 1 -- hidden",
        "SELECT 1 /* hidden */",
        "SELECT 1; DROP TABLE transactions",
    ],
)
def test_the_statement_guard_refuses_writing_forms(engine: str, query: str) -> None:
    """INTO, RETURNING, ANALYZE, DML inside a CTE, comments and stacked statements."""
    connector, _driver, server = build(engine)
    with pytest.raises(ConnectorError):
        list(connector.batches(query))
    assert not getattr(server, "writes", [])


def test_a_word_inside_a_string_literal_is_not_a_write() -> None:
    """A value that merely contains a keyword is still a read."""
    connector, _driver, _server = build("postgres")
    assert connector._assert_select("SELECT * FROM t WHERE memo = 'please delete; -- me'")


@pytest.mark.parametrize("engine", SERVER_ENGINES)
@pytest.mark.parametrize(
    "where",
    [
        "1=1; DROP TABLE transactions",
        "id = 1 -- x",
        "id = 1 /* x */",
        "id IN (SELECT 1) OR 1=1 UNION SELECT 1 INTO x",
    ],
)
def test_pushdown_refuses_an_injected_filter(engine: str, where: str) -> None:
    """Raw filter text with a second statement, a comment or a write is refused."""
    connector, _driver, _server = build(engine)
    with pytest.raises(ConnectorError):
        connector.pushdown("transactions", where)


@pytest.mark.parametrize("engine", SERVER_ENGINES)
def test_a_structured_pushdown_sends_the_value_as_a_parameter(engine: str) -> None:
    """The hostile value never reaches the statement text."""
    connector, driver, _server = build(engine)
    hostile = "1'; DROP TABLE transactions; --"
    report = connector.pushdown_filter("transactions", "id", "=", hostile)
    assert report.rows_in_source == 3
    assert "DROP" not in report.filter_expression
    seen = [str(c) for c in getattr(driver, "statements", [])]
    assert not any("DROP TABLE" in line for line in seen)


def test_a_structured_pushdown_refuses_an_unknown_operator() -> None:
    """Only the listed operators exist."""
    connector, _driver, _server = build("postgres")
    with pytest.raises(ConnectorError):
        connector.pushdown_filter("transactions", "id", "= 1 OR 1=1 --", 1)


def test_a_structured_pushdown_quotes_the_column_name() -> None:
    """A column name carrying SQL is only ever a quoted name: the quote is doubled."""
    connector, _driver, _server = build("postgres")
    report = connector.pushdown_filter("transactions", 'id"; DROP TABLE x; --', "=", 1)
    assert '"id""; DROP TABLE x; --"' in report.filter_expression


def test_scrub_removes_passwords_and_dsn_secrets() -> None:
    """A driver message never carries the password out to the screen."""
    assert "hunter2" not in scrub("could not connect: password=hunter2 host=db")
    assert "hunter2" not in scrub("postgresql://reader:hunter2@db:5432/shop failed")
    assert "hunter2" not in scrub("PWD={hunter2};UID=reader")
    assert "hunter2" not in scrub("bad login for hunter2", "hunter2")
    assert "reader" in scrub("postgresql://reader:hunter2@db:5432/shop")


def test_the_connection_test_hides_the_password_from_driver_errors() -> None:
    """An error from the driver is cleaned before the screen shows it."""

    class Leaky(FakeDriver):
        def connect(self, *_args: Any, **_kwargs: Any) -> Any:
            raise FakeError(
                "FATAL: password=hunter2 rejected for postgresql://reader:hunter2@db/shop"
            )

    profile = ConnectionProfile(engine="postgres", **PROFILES["postgres"])
    result = check_connection(profile, driver=Leaky("postgres"))
    assert result.ok is False
    assert "hunter2" not in result.error


def test_sql_server_warns_when_the_server_accepts_a_write() -> None:
    """No read-only session exists, so an accepted probe write is a visible warning."""
    server = FakeServer(
        engine="sqlserver", tables=[transaction_table("sqlserver")], read_only=False
    )
    driver = FakeDriver("sqlserver", server=server)
    profile = ConnectionProfile(engine="sqlserver", **PROFILES["sqlserver"])
    result = check_connection(profile, driver=driver)
    assert result.ok is True
    assert "db_datareader" in result.warning


def test_sql_server_with_a_datareader_login_has_no_warning() -> None:
    """A login that holds read rights only is refused by the server, so nothing to warn about."""
    server = FakeServer(
        engine="sqlserver", tables=[transaction_table("sqlserver")], permission_denied=True
    )
    driver = FakeDriver("sqlserver", server=server)
    profile = ConnectionProfile(engine="sqlserver", **PROFILES["sqlserver"])
    assert check_connection(profile, driver=driver).warning == ""


@pytest.fixture(autouse=True)
def licensed_connectors() -> Iterator[None]:
    """These tests read through a guard that grants the feature; the guard has its own file."""
    with using_guard(DatabaseImportGuard.unrestricted()):
        yield
