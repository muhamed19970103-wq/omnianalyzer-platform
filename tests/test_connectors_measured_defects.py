"""The connector defects a run against a real server and a real file measured.

Each test below is one defect that was reproduced before it was fixed, and the
number in the docstring is the measurement that found it. The servers are still
the fake driver - no test opens a socket - and the two real sources are a SQLite
file and an ERP export written by the test itself.
"""

from __future__ import annotations

import ipaddress
import sqlite3
import sys
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeColumn, FakeCursor, FakeDriver, FakeServer, FakeTable
from omni.connectors.base import ConnectorError
from omni.connectors.dbapi import (
    DbapiConnector,
    LogicalKind,
    LogicalType,
    ValueCoercionError,
    coerce_value,
)
from omni.connectors.engines import DIALECTS
from omni.connectors.erp import get_adapter, parse_amount, parse_date, read_export
from omni.connectors.profiles import ConnectionProfile, profile_from_url
from omni.connectors.sql import SqliteConnector

PROFILES: dict[str, dict[str, Any]] = {
    "postgres": {"host": "db.example", "database": "shop", "user": "reader"},
    "mysql": {"host": "db.example", "database": "shop", "user": "reader"},
    "sqlserver": {"host": "db.example", "database": "shop", "user": "reader"},
    "oracle": {"host": "db.example", "database": "ORCL", "user": "reader", "schema": "SHOP"},
}


def build(
    engine: str, *, tables: list[FakeTable] | None = None, **server_options: Any
) -> tuple[DbapiConnector, FakeDriver, FakeServer]:
    """A connector driving the real dialect against the fake server."""
    server = FakeServer(engine=engine, tables=tables or [], **server_options)
    driver = FakeDriver(engine, server=server)
    profile = ConnectionProfile(engine=engine, **PROFILES[engine])
    connector = DbapiConnector(profile=profile, dialect=DIALECTS[engine], driver=driver)
    return connector, driver, server


def one_table(engine: str, *columns: FakeColumn) -> list[FakeTable]:
    """A single table carrying the columns a test needs."""
    del engine
    return [FakeTable(name="t", columns=list(columns), schema="public")]


# ---- CD-01 ----------------------------------------------------------------


def test_cd01_the_read_only_guard_is_set_again_after_every_rollback() -> None:
    """CD-01: the guard was set once, and one rollback took it away.

    Measured on PostgreSQL 16.2: ``SET SESSION CHARACTERISTICS AS TRANSACTION READ
    ONLY`` runs inside the transaction the driver already opened, so the first
    ``rollback()`` undid it and the session was writable again - the six write
    probes all came back accepted, and ``enforced`` was False on a server whose
    session guard had been reported as on.
    """
    connector, _driver, _server = build(
        "postgres", tables=one_table("postgres", FakeColumn("id", "23", [1]))
    )
    connector.read_only_proof("t")
    connection = connector.connection
    statements = [sql.upper() for sql, _params in connection.statements]
    applied = [sql for sql in statements if sql.startswith("SET SESSION CHARACTERISTICS")]
    assert len(applied) == 1 + connection.rollbacks
    assert connection.autocommit is False


def test_cd01_the_guard_is_applied_with_the_connection_in_autocommit() -> None:
    """CD-01: the setting is its own committed statement, not part of a transaction."""
    modes: list[bool] = []

    class Recording(FakeCursor):
        """A cursor that notes the connection's mode when the guard statement runs."""

        def execute(self, sql: str, params: Any = None) -> None:
            if sql.upper().startswith("SET SESSION CHARACTERISTICS"):
                modes.append(bool(self.connection.autocommit))
            super().execute(sql, params)

    connector, _driver, _server = build(
        "postgres", tables=one_table("postgres", FakeColumn("id", "23", [1]))
    )
    connection = connector.connection
    connection.cursor = lambda *_args, **_kwargs: Recording(connection)  # type: ignore[method-assign]
    connector.read_only_proof("t")
    assert modes, "the guard statement never ran"
    assert all(modes), "the guard was applied inside an open transaction"


# ---- CD-02 ----------------------------------------------------------------


def test_cd02_a_column_name_from_an_earlier_statement_does_not_type_the_next() -> None:
    """CD-02: the pinned types were kept per connector, keyed by column name.

    Measured on PostgreSQL 16.2: ``SELECT 'abc' AS amount`` followed by
    ``SELECT 12.5::numeric(10,2) AS amount`` on the same connector failed with
    "the postgres driver returned a Decimal for column 'amount', which is not
    text" - the second statement inherited the first statement's type.
    """
    tables = [
        FakeTable(name="texts", columns=[FakeColumn("amount", "25", ["abc"], type_name="text")]),
        FakeTable(
            name="amounts",
            columns=[
                FakeColumn(
                    "amount", "1700", [Decimal("12.50")], precision=10, scale=2, type_name="numeric"
                )
            ],
        ),
    ]
    connector, _driver, _server = build("postgres", tables=tables)
    first = next(iter(connector.batches("SELECT amount FROM texts")))
    second = next(iter(connector.batches("SELECT amount FROM amounts")))
    assert first.column("amount").to_pylist() == ["abc"]
    assert second.column("amount").to_pylist() == [Decimal("12.50")]


def test_cd02_two_columns_of_one_statement_keep_their_own_types(tmp_path: Path) -> None:
    """CD-02: the pin is keyed by position, so each column keeps its own type.

    A pin keyed by name gave the second column the first column's type. The
    same-name query this test used to run is now refused outright by CD-18, because
    a result with two columns of one name cannot be written down without losing
    one of them.
    """
    connector = SqliteConnector(
        _database(
            tmp_path,
            "CREATE TABLE t (id INTEGER, name TEXT);\nINSERT INTO t VALUES (1, 'a'), (2, 'b');\n",
        )
    )
    batch = next(iter(connector.batches("SELECT id, name FROM t")))
    assert batch.column(0).to_pylist() == [1, 2]
    assert batch.column(1).to_pylist() == ["a", "b"]


# ---- CD-03 ----------------------------------------------------------------


def test_cd03_a_refused_statement_leaves_the_connection_usable() -> None:
    """CD-03: after one failure every later statement failed too.

    Measured on PostgreSQL 16.2: a division by zero, then ``SELECT 1`` on the same
    connector, answered "current transaction is aborted, commands ignored until
    end of transaction block" - the connector never rolled the spent transaction
    back, so a user who fixed a typo and retried got a message about a transaction
    they never opened.
    """
    connector, _driver, _server = build(
        "postgres", tables=one_table("postgres", FakeColumn("id", "23", [1]))
    )
    # The fake answers nothing for this statement, so it raises the way a server
    # raises for a statement it refuses.
    with pytest.raises(ConnectorError):
        list(connector.batches("SELECT * FROM missing_table"))
    assert connector.connection.rollbacks >= 1
    batch = next(iter(connector.batches("SELECT id FROM t")))
    assert batch.column("id").to_pylist() == [1]


# ---- CD-04 ----------------------------------------------------------------


def test_cd04_an_undeclared_decimal_whose_first_batch_is_all_null_keeps_reading() -> None:
    """CD-04: a NULL-only first batch pinned the column to ``DECIMAL(1,0)``.

    Measured on PostgreSQL 16.2 over a 300-row table whose ``numeric`` column is
    NULL for the first 100 rows: the read stopped at row 101 with
    "العمود «amount» يحمل قيمة عشرية لا تنسجم مع DECIMAL(1,0)" - valid data,
    refused, because the shape of no digits was taken as the column's shape.
    """
    connector, _driver, _server = build(
        "postgres",
        tables=one_table(
            "postgres",
            FakeColumn(
                "amount",
                "1700",
                [None, None, Decimal("252.50")],
                type_name="numeric",
            ),
        ),
    )
    rows = [
        row
        for batch in connector.batches("SELECT amount FROM t", batch_size=2)
        for row in batch.to_pylist()
    ]
    assert [row["amount"] for row in rows] == [None, None, Decimal("252.50")]


def test_cd04_the_null_only_batch_still_carries_a_decimal_type() -> None:
    """CD-04: the fallback shape is a decimal, not a narrower guess."""
    connector, _driver, _server = build(
        "postgres",
        tables=one_table("postgres", FakeColumn("amount", "1700", [None], type_name="numeric")),
    )
    batch = next(iter(connector.batches("SELECT amount FROM t")))
    field = batch.schema.field("amount").type
    assert pa.types.is_decimal(field)
    assert field.precision == 38


# ---- CD-05 ----------------------------------------------------------------


def test_cd05_a_uuid_column_is_read_as_text() -> None:
    """CD-05: ``uuid`` is mapped to text, and the driver returns a UUID object.

    Measured on PostgreSQL 16.2: a table with a uuid column could not be read at
    all - "the postgres driver returned a UUID for column 'uid', which is not
    text". One such column made every other column of the table unreadable.
    """
    value = uuid.UUID("11111111-1111-1111-1111-111111111111")
    logical = LogicalType(LogicalKind.TEXT)
    assert coerce_value(value, logical, column="uid", engine="postgres") == str(value)


def test_cd05_a_money_column_is_read_as_an_exact_decimal() -> None:
    """CD-05: ``money`` is mapped to a decimal and the driver returns text.

    Measured on PostgreSQL 16.2: "$1,234.56" was refused by the decimal model, so
    a table with a money column could not be read.
    """
    logical = LogicalType(LogicalKind.DECIMAL, 19, 2)
    assert coerce_value("$1,234.56", logical, column="price", engine="postgres") == Decimal(
        "1234.56"
    )
    assert coerce_value("1.234,56 €", logical, column="price", engine="postgres") == Decimal(
        "1234.56"
    )
    assert coerce_value("-$0.05", logical, column="price", engine="postgres") == Decimal("-0.05")


def test_cd05_an_inet_and_an_array_and_a_range_are_read_as_text() -> None:
    """CD-05: three more types psycopg returns as objects, measured the same way."""

    class FakeRange:
        lower = 1
        upper = 5
        bounds = "[)"
        isempty = False

    text = LogicalType(LogicalKind.TEXT)
    assert (
        coerce_value(ipaddress.IPv4Address("10.0.0.1"), text, column="ip", engine="postgres")
        == "10.0.0.1"
    )
    assert (
        coerce_value(ipaddress.IPv4Network("10.0.0.0/24"), text, column="net", engine="postgres")
        == "10.0.0.0/24"
    )
    assert coerce_value([1, 2], text, column="tags", engine="postgres") == "[1, 2]"
    assert coerce_value(FakeRange(), text, column="span", engine="postgres") == "[1,5)"


def test_cd05_a_currency_string_that_is_not_a_number_is_still_refused() -> None:
    """CD-05: the money reader does not become a reader of anything at all."""
    logical = LogicalType(LogicalKind.DECIMAL, 19, 2)
    with pytest.raises(ValueCoercionError):
        coerce_value("about a hundred", logical, column="price", engine="postgres")


# ---- CD-06 ----------------------------------------------------------------


def _database(tmp_path: Path, script: str) -> Path:
    """Build a real SQLite file with the given schema and rows."""
    path = tmp_path / "real.db"
    raw = sqlite3.connect(path)
    raw.executescript(script)
    raw.commit()
    raw.close()
    return path


def test_cd06_a_table_name_holding_a_quote_does_not_hide_the_whole_database(tmp_path: Path) -> None:
    """CD-06: one table name with a quote made ``tables()`` fail for everything.

    Measured on a real SQLite file holding seven tables, one of them named
    ``weird "name``: ``tables()`` raised OMNI-CON-025 for the database, so the
    other six tables could not be listed and ``read_only_proof`` could not run.
    """
    path = _database(
        tmp_path,
        'CREATE TABLE "weird ""name" (x INTEGER);\n'
        'INSERT INTO "weird ""name" VALUES (1);\n'
        "CREATE TABLE plain (id INTEGER);\n"
        "INSERT INTO plain VALUES (1);\n",
    )
    connector = SqliteConnector(path)
    names = [table.name for table in connector.tables()]
    assert names == ["plain", 'weird "name']
    assert connector.read_only_proof().enforced is True
    report = connector.pushdown('weird "name', "x = 1", column="x")
    assert report.rows_in_source == 1


# ---- CD-07 ----------------------------------------------------------------


def test_cd07_a_refused_sqlite_statement_is_a_connector_error(tmp_path: Path) -> None:
    """CD-07: only ``tables()`` was wrapped; every other read raised sqlite3's own.

    Measured on a real SQLite file: ``batches("SELECT * FROM nope")`` raised
    ``sqlite3.OperationalError`` straight through the connector's taxonomy.
    """
    connector = SqliteConnector(_database(tmp_path, "CREATE TABLE t (x INTEGER);"))
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches("SELECT * FROM nope"))
    assert getattr(caught.value, "code", "") == "OMNI-CON-025"
    with pytest.raises(ConnectorError):
        connector.count("SELECT * FROM nope")
    with pytest.raises(ConnectorError):
        connector.pushdown("nope", "x = 1", column="x")


# ---- CD-08 ----------------------------------------------------------------


def test_cd08_a_sqlite_column_that_holds_two_types_is_refused_by_name(tmp_path: Path) -> None:
    """CD-08: a mixed column raised pyarrow's own ``ArrowInvalid``.

    Measured on a real SQLite file whose column held 42, 'text here', 3.5 and
    NULL: "Could not convert 'text here' with type str: tried to convert to
    int64" - a pyarrow message naming no column of the user's data.
    """
    connector = SqliteConnector(
        _database(
            tmp_path,
            "CREATE TABLE mixed (id INTEGER, v);\n"
            "INSERT INTO mixed VALUES (1, 42), (2, 'text here');\n",
        )
    )
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches("SELECT v FROM mixed"))
    assert getattr(caught.value, "code", "") == "OMNI-CON-034"
    assert caught.value.context["column"] == "v"


def test_cd08_one_sqlite_column_keeps_one_type_across_batches(tmp_path: Path) -> None:
    """CD-08: the same column came back as int64, string, double and null.

    Measured with batch_size=1 over a mixed column: four batches, four different
    Arrow types for one column, which no consumer can concatenate.
    """
    connector = SqliteConnector(
        _database(
            tmp_path,
            "CREATE TABLE t (id INTEGER, v);\nINSERT INTO t VALUES (1, 42), (2, 43), (3, NULL);\n",
        )
    )
    batches = list(connector.batches("SELECT v FROM t ORDER BY id", batch_size=1))
    types = {batch.schema.field("v").type for batch in batches}
    assert types == {pa.int64()}
    assert [row["v"] for batch in batches for row in batch.to_pylist()] == [42, 43, None]


# ---- CD-09 ----------------------------------------------------------------


def _export(tmp_path: Path, name: str, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


DYNAMICS_HEADER = "Voucher,Line number,Date,Main account,Account name,Text,Debit,Credit,Currency\n"


def test_cd09_a_line_number_written_as_1_0_is_read_as_1(tmp_path: Path) -> None:
    """CD-09: ``int("1.0")`` ended the whole export with a bare ``ValueError``.

    Measured on a Dynamics export written out of a spreadsheet: the read raised
    ``ValueError: invalid literal for int() with base 10: '1.0'`` with no line
    number and no rejected row.
    """
    path = _export(
        tmp_path,
        "dyn.csv",
        DYNAMICS_HEADER
        + "V1,1.0,2024-01-02,1000,Cash,first,10.00,0,EGP\n"
        + "V1,2.0,2024-01-02,2000,Sales,second,0,10.00,EGP\n",
    )
    result = read_export(path, get_adapter("dynamics365-csv"))
    assert [row["line_no"] for row in result.rows] == [1, 2]
    assert result.rejected == []


def test_cd09_a_line_number_with_a_real_fraction_is_a_rejected_row(tmp_path: Path) -> None:
    """CD-09: a value that is not a line number is reported, not raised."""
    path = _export(
        tmp_path,
        "dyn.csv",
        DYNAMICS_HEADER + "V1,1.5,2024-01-02,1000,Cash,bad,10.00,0,EGP\n",
    )
    result = read_export(path, get_adapter("dynamics365-csv"))
    assert result.rows == []
    assert [(row.line, row.field) for row in result.rejected] == [(2, "line_no")]


# ---- CD-10 ----------------------------------------------------------------


def test_cd10_a_blank_line_before_the_header_is_not_the_header(tmp_path: Path) -> None:
    """CD-10: a leading blank line produced empty records and no rejection.

    Measured on a real export with one blank line first: the header came back as
    ``[]``, all nine fields were reported missing, and the three data rows were
    imported as three empty records with nothing rejected.
    """
    path = _export(
        tmp_path,
        "dyn.csv",
        "\n" + DYNAMICS_HEADER + "V1,1,2024-01-02,1000,Cash,line,10.00,0,EGP\n",
    )
    result = read_export(path, get_adapter("dynamics365-csv"))
    assert result.missing_fields == []
    assert result.rows == [
        {
            "document_no": "V1",
            "line_no": 1,
            "posting_date": "2024-01-02",
            "account_code": "1000",
            "account_name": "Cash",
            "description": "line",
            "debit": Decimal("10.00"),
            "credit": Decimal("0"),
            "currency": "EGP",
        }
    ]


# ---- CD-11 ----------------------------------------------------------------


def test_cd11_a_utf8_bom_under_a_single_byte_profile_does_not_lose_the_first_field(
    tmp_path: Path,
) -> None:
    """CD-11: the mark stayed in front of the first header and hid its column.

    Measured on a UTF-8 export read with the SAP profile (cp1252): the header was
    ``['ï»¿Belegnummer', ...]``, ``document_no`` was reported missing, and the row
    was still imported without it.
    """
    path = _export(
        tmp_path,
        "sap.csv",
        "\ufeffBelegnummer;Position;Buchungsdatum;Kontonummer;Kontobezeichnung;Text;"
        "Soll;Haben;Waehrung;Steuerkennzeichen\n"
        "1000;1;02.01.2024;4000;Kasse;text;1.234,56;0;EUR;\n",
    )
    result = read_export(path, get_adapter("sap-alv"))
    assert result.missing_fields == []
    assert result.rows[0]["document_no"] == "1000"
    assert result.rows[0]["debit"] == Decimal("1234.56")


# ---- CD-12 ----------------------------------------------------------------


def test_cd12_an_amount_written_in_another_format_is_refused_not_rescaled(
    tmp_path: Path,
) -> None:
    """CD-12: "12.345,67" under a US profile was imported as 12.34567.

    Measured with the QuickBooks profile, whose decimal separator is "." and whose
    thousands separator is ",": the separators were removed first, so a
    European-written 12345.67 became 12.34567 - a wrong money value, silently.
    """
    path = _export(
        tmp_path,
        "qbo.csv",
        "Num,Date,Account Code,Account Name,Memo,Debit,Credit,Currency\n"
        'N1,01/02/2024,1000,Cash,"x","12.345,67",0,USD\n',
    )
    result = read_export(path, get_adapter("quickbooks-csv"))
    assert result.rows == []
    assert [(row.line, row.field) for row in result.rejected] == [(2, "debit")]


def test_cd12_a_correctly_written_amount_still_reads(tmp_path: Path) -> None:
    """CD-12: the check is on the order of the separators, not on their presence."""
    path = _export(
        tmp_path,
        "qbo.csv",
        "Num,Date,Account Code,Account Name,Memo,Debit,Credit,Currency\n"
        'N1,01/02/2024,1000,Cash,"x","12,345.67",0,USD\n',
    )
    result = read_export(path, get_adapter("quickbooks-csv"))
    assert result.rows[0]["debit"] == Decimal("12345.67")


# ---- CD-13 ----------------------------------------------------------------


def test_cd13_a_port_that_is_not_a_number_is_a_connector_error() -> None:
    """CD-13: a typo in a pasted connection string raised ``ValueError``.

    Measured on the "paste a connection string" path: ``postgresql://u:p@host:notaport/db``
    raised ``ValueError: Port could not be cast to integer value`` and
    ``:70000`` raised ``ValueError: Port out of range``, neither translated and
    neither naming the field.
    """
    for url in (
        "postgresql://u:p@host:notaport/db",
        "postgresql://u:p@host:70000/db",
    ):
        with pytest.raises(ConnectorError) as caught:
            profile_from_url(url)
        assert getattr(caught.value, "code", "") == "OMNI-CON-041"
    with pytest.raises(ConnectorError):
        ConnectionProfile.from_dict({"engine": "postgres", "port": "abc"})


# ---- CD-14 ----------------------------------------------------------------


def test_cd14_the_row_limit_is_spelled_the_way_each_engine_spells_it() -> None:
    """CD-14: every engine was given ``FETCH FIRST``, which two of them do not have.

    MySQL has ``LIMIT`` and SQL Server has ``TOP``; ``FETCH FIRST`` is a syntax
    error on both, so a limited read was broken on half the engines the product
    ships.
    """
    statements = {}
    for engine in DIALECTS:
        profile = ConnectionProfile(engine=engine, host="h", database="d", user="u")
        connector = DbapiConnector.__new__(DbapiConnector)
        connector.profile = profile
        connector.dialect = DIALECTS[engine]
        statements[engine] = connector.select_all("transactions", limit=10)
    assert statements["postgres"].endswith("FETCH FIRST 10 ROWS ONLY")
    assert statements["oracle"].endswith("FETCH FIRST 10 ROWS ONLY")
    assert statements["mysql"].endswith("LIMIT 10")
    assert statements["sqlserver"].startswith("SELECT TOP (10) ")


# ---- CD-15 ----------------------------------------------------------------


def test_cd15_the_plan_of_a_parameterised_pushdown_is_a_plan() -> None:
    """CD-15: the plan was asked for with the placeholder and no value.

    Measured on PostgreSQL 16.2: ``pushdown_filter`` always reported
    "plan unavailable: syntax error at or near %" and then added "no index
    reported", so the safe path - the only one that takes a value from a user -
    never showed a plan at all.
    """
    connector, _driver, _server = build(
        "postgres", tables=one_table("postgres", FakeColumn("id", "23", [1, 2, 3]))
    )
    report = connector.pushdown_filter("t", "id", ">", 1)
    plans = [
        (sql, params)
        for sql, params in connector.connection.statements
        if sql.upper().startswith("EXPLAIN")
    ]
    assert plans, "the plan was never asked for"
    assert all(params for _sql, params in plans), "the plan was asked for without its parameter"
    assert not any("plan unavailable" in line for line in report.plan)


# ---- CD-16 ----------------------------------------------------------------

NETSUITE_HEADER = "Document Number,Line,Date,Account,Account Name,Memo,Debit,Credit,Currency\n"


def test_cd16_a_thousands_group_that_is_not_three_digits_is_refused() -> None:
    """CD-16: "12,34" under a US profile was imported as 1234.

    Measured on the NetSuite profile, whose thousands separator is "," and whose
    decimal separator is ".": the comma was removed before the value was read, so
    12.34 became 1234, a hundredfold money error nobody would see. That shape is
    what a file written with a comma decimal separator looks like when it is read
    under the wrong profile, so the reader refuses it instead of guessing.
    """
    profile = get_adapter("netsuite-csv")
    for text in ("12,34", "1,2345", "1,23,456"):
        with pytest.raises(ConnectorError) as caught:
            parse_amount(text, profile)
        assert caught.value.code == "OMNI-CON-015"
        assert "بروفايل" in str(caught.value)


def test_cd16_a_correctly_grouped_amount_still_reads() -> None:
    """CD-16: the check is on the group size, not on the separator being there."""
    assert parse_amount("1,234.56", get_adapter("netsuite-csv")) == Decimal("1234.56")
    assert parse_amount("1.234,56", get_adapter("sap-alv")) == Decimal("1234.56")
    assert parse_amount("1,234,567", get_adapter("netsuite-csv")) == Decimal("1234567")
    assert parse_amount("12,34", get_adapter("sap-alv")) == Decimal("12.34")


def test_cd16_a_broken_group_rejects_the_row_and_the_export_keeps_reading(
    tmp_path: Path,
) -> None:
    """CD-16: the refusal is a rejected row that names the field, not a dead export."""
    path = _export(
        tmp_path,
        "ns.csv",
        NETSUITE_HEADER
        + 'N1,1,01/02/2024,1000,Cash,"x","12,34",0,USD\n'
        + 'N2,1,01/02/2024,1000,Cash,"y","1,234.56",0,USD\n',
    )
    result = read_export(path, get_adapter("netsuite-csv"))
    assert [(row.line, row.field) for row in result.rejected] == [(2, "debit")]
    assert [row["debit"] for row in result.rows] == [Decimal("1234.56")]


# ---- CD-17 ----------------------------------------------------------------


def test_cd17_an_amount_in_arabic_indic_digits_reads_as_the_same_decimal() -> None:
    """CD-17: "١٢٣٤٫٥٦" was refused as "the amount is not a number".

    Measured on an Arabic Windows export: the digits are Arabic-Indic (U+0660 to
    U+0669), the decimal separator is U+066B and the thousands separator is
    U+066C. The product's own number reader folds all of them
    (``omni.rules.normalize.normalize_digits``); this reader refused them.
    """
    assert parse_amount(
        "\u0661\u0662\u0663\u0664\u066b\u0665\u0666", get_adapter("netsuite-csv")
    ) == Decimal("1234.56")
    assert parse_amount(
        "\u0661\u066c\u0662\u0663\u0664\u066b\u0665\u0666", get_adapter("sap-alv")
    ) == Decimal("1234.56")


def test_cd17_bidi_marks_and_a_unicode_minus_do_not_make_a_number_unreadable() -> None:
    """CD-17: an RTL mark around a number refused it, and U+2212 was not a minus."""
    profile = get_adapter("netsuite-csv")
    assert parse_amount("\u200f1,234.56\u200f", profile) == Decimal("1234.56")
    assert parse_amount("\u061c12.50\u061c", profile) == Decimal("12.50")
    assert parse_amount("\u221212.50", profile) == Decimal("-12.50")
    assert parse_amount("\u2212\u0661\u0662\u066b\u0665\u0660", profile) == Decimal("-12.50")


def test_cd17_a_date_in_arabic_indic_digits_reads() -> None:
    """CD-17: the same fold belongs on the date, which refused it the same way."""
    assert (
        parse_date(
            "\u0661\u0662/\u0661\u0662/\u0662\u0660\u0662\u0666", get_adapter("netsuite-csv")
        )
        == "2026-12-12"
    )


# ---- CD-18 ----------------------------------------------------------------


def test_cd18_a_result_with_two_columns_of_one_name_is_refused_by_name(
    tmp_path: Path,
) -> None:
    """CD-18: two columns under one name were handed out, and one was lost later.

    Measured by the storage owner on ١٠ ديسمبر ٢٠٢٦: a join returns
    ``id, amount, amount``, the write succeeds, and the step that turns the batch
    into a mapping keeps only the last ``amount``. The first column's money is gone
    and the row still reads "done". The connector hands out the batch, so the
    refusal belongs here, with the columns named and the alias written out.
    """
    connector = SqliteConnector(
        _database(
            tmp_path,
            "CREATE TABLE t (id INTEGER, amount NUMERIC);\nINSERT INTO t VALUES (1, 10.00);\n",
        )
    )
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches("SELECT id, amount, amount FROM t"))
    assert caught.value.code == "OMNI-CON-066"
    assert caught.value.context["duplicate_columns"] == ["amount"]
    assert "amount AS amount_1" in str(caught.value)


def test_cd18_two_aliased_columns_pass_with_both_values(tmp_path: Path) -> None:
    """CD-18: the way out works, and each column keeps its own value."""
    connector = SqliteConnector(
        _database(
            tmp_path,
            "CREATE TABLE a (id INTEGER, amount NUMERIC);\n"
            "CREATE TABLE b (id INTEGER, amount NUMERIC);\n"
            "INSERT INTO a VALUES (1, 10.00);\nINSERT INTO b VALUES (1, 30.00);\n",
        )
    )
    batch = next(
        iter(
            connector.batches(
                "SELECT a.id, a.amount AS a_amount, b.amount AS b_amount FROM a JOIN b ON a.id = b.id"
            )
        )
    )
    assert batch.schema.names == ["id", "a_amount", "b_amount"]
    assert batch.column(1).to_pylist() == [Decimal("10")]
    assert batch.column(2).to_pylist() == [Decimal("30")]


def test_cd18_the_server_connector_refuses_it_too() -> None:
    """CD-18: the DB-API connector is the same boundary, so it refuses the same way."""
    connector, _driver, _server = build(
        "postgres",
        tables=one_table("postgres", FakeColumn("amount", "1700", ["10.00"])),
    )
    with pytest.raises(ConnectorError) as caught:
        list(connector.batches("SELECT amount, amount FROM t"))
    assert caught.value.code == "OMNI-CON-066"
