"""What the connector's text guard refuses, and what it still lets through.

``docs/connectors-guard-limits.md`` is written from this file: every "refused"
line here is a claim the doc makes, and every entry under the gaps is a
statement that the text guard does *not* decide, with the guard that has to
cover it instead. ``tests/test_connectors_hardening.py`` holds the injection
cases; this file pins the rule itself, so the doc and the code cannot drift.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omni.connectors.base import ConnectorError
from omni.connectors.engines import SERVER_ENGINES
from omni.connectors.licensing import DatabaseImportGuard, using_guard
from test_connectors_engines import build

MULTI_STATEMENT_CODE = "OMNI-CON-016"
NOT_A_READ_CODE = "OMNI-CON-017"


@pytest.fixture(autouse=True)
def licensed_connectors() -> Iterator[None]:
    """The licence guard is tested in its own file; here only the text guard matters."""
    with using_guard(DatabaseImportGuard.unrestricted()):
        yield


def _refused(engine: str, query: str) -> ConnectorError:
    """Assert the guard refuses ``query`` on ``engine`` and return the error."""
    connector, _driver, server = build(engine)
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches(query))
    assert not getattr(server, "writes", []), "a refused statement reached the fake server"
    return caught.value


class TestWhatTheTextGuardStops:
    """One statement, no comment, and no word that writes or locks."""

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        [
            "DELETE FROM transactions",
            "delete from transactions",
            "INSERT INTO transactions VALUES (1)",
            "UPDATE transactions SET amount = 0",
            "MERGE INTO transactions t USING staging s ON t.id = s.id",
            "DROP TABLE transactions",
            "TRUNCATE TABLE transactions",
            "CREATE TABLE probe (a integer)",
            "ALTER TABLE transactions ADD COLUMN b integer",
            "GRANT SELECT ON transactions TO public",
            "REVOKE SELECT ON transactions FROM public",
            "CALL refresh_totals()",
            "EXEC refresh_totals",
            "COPY transactions FROM '/tmp/rows.csv'",
            "SET default_transaction_read_only = off",
            "LOCK TABLE transactions IN EXCLUSIVE MODE",
            "VACUUM transactions",
            "ANALYZE transactions",
            "VALUES (1), (2)",
            "TABLE transactions",
            "COMMIT",
            "BEGIN",
        ],
    )
    def test_a_statement_that_is_not_a_read_is_refused(self, engine: str, query: str) -> None:
        """Every head word that is not select, with or explain is refused locally."""
        error = _refused(engine, query)
        assert getattr(error, "code", "") == NOT_A_READ_CODE

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        [
            "SELECT * INTO backup FROM transactions",
            "SELECT * FROM transactions FOR UPDATE",
            "EXPLAIN ANALYZE SELECT * FROM transactions",
            "WITH x AS (DELETE FROM transactions RETURNING *) SELECT * FROM x",
            "SELECT * FROM transactions RETURNING id",
        ],
    )
    def test_a_write_hidden_inside_a_read_is_refused(self, engine: str, query: str) -> None:
        """The writing word is found wherever it sits, not only in the first position."""
        error = _refused(engine, query)
        assert getattr(error, "code", "") == NOT_A_READ_CODE

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        [
            "SELECT 1 -- hidden",
            "SELECT 1 /* hidden */",
            "SELECT 1 # hidden",
            "SELECT 1 /* hidden",
        ],
    )
    def test_a_comment_is_refused(self, engine: str, query: str) -> None:
        """A comment is refused on its own, whatever follows it."""
        error = _refused(engine, query)
        assert getattr(error, "code", "") == NOT_A_READ_CODE

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        ["SELECT 1; SELECT 2", "SELECT 1;DROP TABLE transactions"],
    )
    def test_a_second_statement_is_refused(self, engine: str, query: str) -> None:
        """A semicolon between two statements is refused; a lone trailing one is not."""
        error = _refused(engine, query)
        assert getattr(error, "code", "") in {MULTI_STATEMENT_CODE, NOT_A_READ_CODE}

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    def test_an_empty_statement_is_refused(self, engine: str) -> None:
        """Nothing to run is still not a read statement."""
        assert getattr(_refused(engine, ""), "code", "") == NOT_A_READ_CODE


class TestWhatTheTextGuardLetsThrough:
    """The three read heads, and a keyword that is only a value."""

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        [
            "SELECT 1",
            "select amount from transactions",
            "SeLeCt amount FROM transactions",
            "WITH totals AS (SELECT 1) SELECT * FROM totals",
            "EXPLAIN SELECT 1",
            "SELECT\n  1",
            "SELECT 1 ",
        ],
    )
    def test_a_read_statement_passes(self, engine: str, query: str) -> None:
        """The statement is accepted and reaches the server."""
        connector, _driver, _server = build(engine)
        assert connector._assert_select(query) == query.strip()

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    def test_one_trailing_semicolon_is_trimmed(self, engine: str) -> None:
        """A single statement may end with a semicolon; that is not a second statement."""
        connector, _driver, _server = build(engine)
        assert connector._assert_select("SELECT 1;") == "SELECT 1"

    def test_a_keyword_inside_a_string_literal_is_not_a_write(self) -> None:
        """The scan looks outside quotes, so a value may say "delete" and "into"."""
        connector, _driver, _server = build("postgres")
        query = "SELECT * FROM transactions WHERE memo = 'please delete; -- into me'"
        assert connector._assert_select(query) == query

    def test_a_quoted_name_may_hold_a_semicolon(self) -> None:
        """A quoted identifier is a name, not a statement separator."""
        connector, _driver, _server = build("postgres")
        query = 'SELECT "a;b" FROM transactions'
        assert connector._assert_select(query) == query


class TestTheKnownGaps:
    """Statements the text guard accepts, and the guard that has to cover them.

    Each case is here because the doc promises it: the text guard is a refusal at
    the door, not a proof that a statement cannot write.
    """

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    @pytest.mark.parametrize(
        "query",
        [
            # A sequence advances on a read. Nothing in the text guard detects it;
            # the session guard and a SELECT-only login are the real answer.
            "SELECT nextval('transactions_id_seq')",
            # A function may write inside the engine's own session. No function
            # body is inspected here.
            "SELECT refresh_totals()",
            # A long read is not a write, and there is no statement timeout.
            "SELECT pg_sleep(10)",
        ],
    )
    def test_the_text_guard_accepts_it(self, engine: str, query: str) -> None:
        """The gap is real: the guard accepts the statement."""
        connector, _driver, _server = build(engine)
        assert connector._assert_select(query) == query

    @pytest.mark.parametrize("engine", SERVER_ENGINES)
    def test_a_filter_value_is_not_text_when_it_is_structured(self, engine: str) -> None:
        """``pushdown_filter`` sends the value as a parameter, so it never becomes SQL."""
        connector, driver, _server = build(engine)
        hostile = "1'; DROP TABLE transactions; --"
        report = connector.pushdown_filter("transactions", "id", "=", hostile)
        assert "DROP" not in report.filter_expression
        sent = [str(statement) for statement in getattr(driver, "statements", [])]
        assert not any("DROP TABLE" in line for line in sent)
