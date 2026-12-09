"""The type maps: what each engine's type becomes, and where a digit would be lost.

The rule under test is the one that matters for accounting: a numeric or money
column becomes an exact :class:`decimal.Decimal` in an Arrow decimal column, and a
value that does not fit is refused rather than rounded.
"""

from __future__ import annotations

import datetime as dt
import sys
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeColumn, FakeDriver, FakeServer, FakeTable
from omni.connectors.base import ConnectorError
from omni.connectors.dbapi import (
    ColumnMeta,
    DecimalPrecisionError,
    LogicalKind,
    LogicalType,
    ValueCoercionError,
    coerce_value,
    decimal_shape,
    fit_decimal,
    parse_declared,
)
from omni.connectors.engines import DIALECTS
from omni.connectors.licensing import DatabaseImportGuard, using_guard
from omni.connectors.profiles import ConnectionProfile


class TestDeclaredNames:
    """Reading a type name back into a base name and its arguments."""

    @pytest.mark.parametrize(
        ("text", "base", "args"),
        [
            ("NUMERIC(18,2)", "NUMERIC", (18, 2)),
            ("decimal(10, 4)", "DECIMAL", (10, 4)),
            ("TIMESTAMP(6) WITH TIME ZONE", "TIMESTAMP WITH TIME ZONE", (6,)),
            ("varchar2(100 CHAR)", "VARCHAR2", ()),
            ("bigint unsigned", "BIGINT", ()),
            ("NUMBER", "NUMBER", ()),
        ],
    )
    def test_parse(self, text: str, base: str, args: tuple[int, ...]) -> None:
        """The base name survives the parentheses and the suffix."""
        declared = parse_declared(text)
        assert declared.base == base
        assert declared.args == args


class TestEngineTypeMaps:
    """The same column, named four ways, resolved to one kind."""

    @pytest.mark.parametrize(
        ("engine", "type_name", "kind"),
        [
            ("postgres", "numeric(18,2)", LogicalKind.DECIMAL),
            ("postgres", "money", LogicalKind.DECIMAL),
            ("postgres", "timestamp with time zone", LogicalKind.TIMESTAMP_TZ),
            ("postgres", "timestamp without time zone", LogicalKind.TIMESTAMP),
            ("postgres", "bytea", LogicalKind.BINARY),
            ("postgres", "jsonb", LogicalKind.JSON),
            ("postgres", "uuid", LogicalKind.TEXT),
            ("mysql", "decimal(18,2)", LogicalKind.DECIMAL),
            ("mysql", "datetime", LogicalKind.TIMESTAMP),
            ("mysql", "time", LogicalKind.DURATION),
            ("mysql", "tinyint(1)", LogicalKind.BOOLEAN),
            ("mysql", "json", LogicalKind.JSON),
            ("mysql", "blob", LogicalKind.BINARY),
            ("sqlserver", "decimal(18,2)", LogicalKind.DECIMAL),
            ("sqlserver", "money", LogicalKind.DECIMAL),
            ("sqlserver", "datetimeoffset", LogicalKind.TIMESTAMP_TZ),
            ("sqlserver", "uniqueidentifier", LogicalKind.TEXT),
            ("sqlserver", "varbinary", LogicalKind.BINARY),
            ("oracle", "NUMBER(18,2)", LogicalKind.DECIMAL),
            ("oracle", "NUMBER(10,0)", LogicalKind.DECIMAL),
            ("oracle", "DATE", LogicalKind.TIMESTAMP),
            ("oracle", "TIMESTAMP WITH TIME ZONE", LogicalKind.TIMESTAMP_TZ),
            ("oracle", "CLOB", LogicalKind.TEXT),
            ("oracle", "BLOB", LogicalKind.BINARY),
            ("oracle", "DB_TYPE_NUMBER", LogicalKind.DECIMAL),
        ],
    )
    def test_resolution(self, engine: str, type_name: str, kind: LogicalKind) -> None:
        """Each engine's own spelling resolves to the same value model."""
        resolved = DIALECTS[engine].types.resolve(ColumnMeta(name="c", type_name=type_name))
        assert resolved.kind is kind

    def test_declared_precision_is_kept(self) -> None:
        """A declared shape becomes the Arrow decimal shape."""
        resolved = DIALECTS["postgres"].types.resolve(
            ColumnMeta(name="amount", type_name="numeric(18,2)")
        )
        assert (resolved.precision, resolved.scale) == (18, 2)
        assert resolved.arrow() == pa.decimal128(18, 2)

    def test_money_carries_its_engine_shape(self) -> None:
        """SQL Server money is four decimal places, by the engine's definition."""
        resolved = DIALECTS["sqlserver"].types.resolve(ColumnMeta(name="amount", type_name="money"))
        assert (resolved.precision, resolved.scale) == (19, 4)

    def test_cursor_precision_fills_in_when_the_name_has_none(self) -> None:
        """A description that reports precision is used when the type name has none."""
        resolved = DIALECTS["oracle"].types.resolve(
            ColumnMeta(name="amount", type_name="NUMBER", precision=12, scale=3)
        )
        assert (resolved.precision, resolved.scale) == (12, 3)

    def test_an_unknown_type_is_text(self) -> None:
        """An unrecognised name falls back to text rather than to a guess at money."""
        resolved = DIALECTS["postgres"].types.resolve(
            ColumnMeta(name="c", type_name="omni_custom_type")
        )
        assert resolved.kind is LogicalKind.TEXT


class TestArrowTypes:
    """Every kind has one Arrow type, and a decimal carries its shape."""

    @pytest.mark.parametrize(
        ("logical", "expected"),
        [
            (LogicalType(LogicalKind.BOOLEAN), "bool"),
            (LogicalType(LogicalKind.INTEGER), "int64"),
            (LogicalType(LogicalKind.FLOAT), "double"),
            (LogicalType(LogicalKind.TEXT), "string"),
            (LogicalType(LogicalKind.JSON), "string"),
            (LogicalType(LogicalKind.DATE), "date32[day]"),
            (LogicalType(LogicalKind.TIME), "time64[us]"),
            (LogicalType(LogicalKind.DURATION), "duration[us]"),
            (LogicalType(LogicalKind.TIMESTAMP), "timestamp[us]"),
            (LogicalType(LogicalKind.TIMESTAMP_TZ), "timestamp[us, tz=UTC]"),
            (LogicalType(LogicalKind.BINARY), "binary"),
            (LogicalType(LogicalKind.NULL), "null"),
        ],
    )
    def test_kind_to_arrow(self, logical: LogicalType, expected: str) -> None:
        """The mapping is fixed, so a report can name it."""
        assert str(logical.arrow()) == expected

    def test_a_decimal_without_a_shape_is_refused(self) -> None:
        """A decimal column must have its shape resolved before a batch is built."""
        with pytest.raises(ConnectorError) as caught:
            LogicalType(LogicalKind.DECIMAL).arrow()
        assert getattr(caught.value, "code", "") == "OMNI-CON-037"

    def test_a_wide_decimal_uses_decimal256(self) -> None:
        """More than 38 digits needs the wider Arrow type, and it is available."""
        wide = LogicalType(LogicalKind.DECIMAL, 45, 2)
        assert pa.types.is_decimal256(wide.arrow())


class TestDecimalShape:
    """How many digits a value needs, computed rather than estimated."""

    @pytest.mark.parametrize(
        ("value", "shape"),
        [
            (Decimal("0.10"), (0, 2)),
            (Decimal("1"), (1, 0)),
            (Decimal("1234567890.12"), (10, 2)),
            (Decimal("0"), (0, 0)),
            (Decimal("-7.5"), (1, 1)),
            (Decimal("0.000"), (0, 3)),
        ],
    )
    def test_shape(self, value: Decimal, shape: tuple[int, int]) -> None:
        """Leading zeros do not count as integer digits."""
        assert decimal_shape(value) == shape

    def test_fit_uses_the_widest_value_in_the_batch(self) -> None:
        """The batch's own values decide the shape, exactly."""
        fitted = fit_decimal(
            [Decimal("1.10"), Decimal("22.25"), None], column="amount", engine="postgres"
        )
        assert (fitted.precision, fitted.scale) == (4, 2)

    def test_fit_refuses_a_float(self) -> None:
        """A float in an exact column is refused, not rounded."""
        with pytest.raises(ValueCoercionError):
            fit_decimal([1.5], column="amount", engine="postgres")


class TestCoercion:
    """One driver value at a time."""

    def test_decimal_from_string_is_exact(self) -> None:
        """A driver that hands back text still yields an exact Decimal."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        assert coerce_value("1234.56", logical, column="amount", engine="postgres") == Decimal(
            "1234.56"
        )

    def test_decimal_from_float_is_refused_by_default(self) -> None:
        """A binary float cannot be turned back into the decimal it came from."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        with pytest.raises(ValueCoercionError) as caught:
            coerce_value(0.1, logical, column="amount", engine="postgres")
        assert "float" in str(caught.value)
        assert caught.value.code == "OMNI-CON-034"

    def test_decimal_from_float_when_asked_deliberately(self) -> None:
        """The caller may opt in, knowing the digits are already gone."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        coerced = coerce_value(
            0.1, logical, column="amount", engine="postgres", allow_float_decimal=True
        )
        assert coerced == Decimal("0.1")

    def test_more_scale_than_declared_is_refused(self) -> None:
        """A third decimal place would be rounded away, so it is an error."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        with pytest.raises(DecimalPrecisionError) as caught:
            coerce_value(Decimal("1.567"), logical, column="amount", engine="postgres")
        assert "CAST" in str(caught.value)
        assert caught.value.context["column"] == "amount"

    def test_more_integer_digits_than_declared_is_refused(self) -> None:
        """Seventeen integer digits do not fit DECIMAL(18,2) with two decimals."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        with pytest.raises(DecimalPrecisionError):
            coerce_value(Decimal("12345678901234567.00"), logical, column="a", engine="postgres")

    def test_a_boolean_is_not_a_decimal(self) -> None:
        """True is not 1 in a money column."""
        logical = LogicalType(LogicalKind.DECIMAL, 18, 2)
        with pytest.raises(ValueCoercionError):
            coerce_value(True, logical, column="amount", engine="postgres")

    def test_integer_from_an_integral_decimal(self) -> None:
        """Oracle hands back NUMBER as Decimal even for an id column."""
        assert (
            coerce_value(
                Decimal("42"), LogicalType(LogicalKind.INTEGER), column="id", engine="oracle"
            )
            == 42
        )

    def test_integer_refuses_a_fraction(self) -> None:
        """Truncating a fraction would be a silent change of the value."""
        with pytest.raises(ValueCoercionError):
            coerce_value(
                Decimal("42.5"), LogicalType(LogicalKind.INTEGER), column="id", engine="oracle"
            )

    def test_boolean_from_one_and_zero(self) -> None:
        """A bit column arrives as 1 or 0 on some drivers."""
        logical = LogicalType(LogicalKind.BOOLEAN)
        assert coerce_value(1, logical, column="flag", engine="mysql") is True
        assert coerce_value("false", logical, column="flag", engine="mysql") is False

    def test_date_from_datetime(self) -> None:
        """A driver that ignores the declared date still lands on a date."""
        logical = LogicalType(LogicalKind.DATE)
        assert coerce_value(
            dt.datetime.fromisoformat("2026-01-02T10:00:00"), logical, column="d", engine="postgres"
        ) == dt.date(2026, 1, 2)

    def test_time_from_timedelta(self) -> None:
        """Oracle and MySQL report a time of day as a duration."""
        logical = LogicalType(LogicalKind.TIME)
        assert coerce_value(
            dt.timedelta(hours=10, minutes=30), logical, column="t", engine="mysql"
        ) == dt.time(10, 30)

    def test_time_beyond_one_day_is_refused(self) -> None:
        """MySQL's TIME can exceed a day; a time-of-day column cannot hold it."""
        with pytest.raises(ValueCoercionError):
            coerce_value(
                dt.timedelta(hours=30), LogicalType(LogicalKind.TIME), column="t", engine="mysql"
            )

    def test_duration_keeps_the_whole_span(self) -> None:
        """A duration column keeps 838 hours, which MySQL allows."""
        logical = LogicalType(LogicalKind.DURATION)
        assert coerce_value(
            dt.timedelta(hours=838), logical, column="d", engine="mysql"
        ) == dt.timedelta(hours=838)

    def test_aware_timestamp_in_a_naive_column_is_moved_to_utc(self) -> None:
        """The instant is kept; only the zone label is dropped."""
        logical = LogicalType(LogicalKind.TIMESTAMP)
        value = dt.datetime(2026, 1, 2, 12, tzinfo=dt.timezone(dt.timedelta(hours=2)))
        assert coerce_value(value, logical, column="ts", engine="mysql") == (
            dt.datetime.fromisoformat("2026-01-02T10:00:00")
        )

    def test_naive_timestamp_in_an_aware_column_is_refused(self) -> None:
        """A timestamp without a zone is an ambiguous instant, not a fact."""
        with pytest.raises(ValueCoercionError) as caught:
            coerce_value(
                dt.datetime.fromisoformat("2026-01-02T10:00:00"),
                LogicalType(LogicalKind.TIMESTAMP_TZ),
                column="ts",
                engine="postgres",
            )
        assert "ambiguous" in str(caught.value)

    def test_text_from_bytes(self) -> None:
        """A driver that returns UTF-8 bytes for text is decoded."""
        assert (
            coerce_value(b"abc", LogicalType(LogicalKind.TEXT), column="m", engine="postgres")
            == "abc"
        )

    def test_bad_utf8_is_refused(self) -> None:
        """Bytes that are not UTF-8 are refused instead of replaced."""
        with pytest.raises(ValueCoercionError):
            coerce_value(b"\xff\xfe", LogicalType(LogicalKind.TEXT), column="m", engine="postgres")

    def test_json_mapping_is_serialised(self) -> None:
        """A JSON column that arrives as a dict is written as compact JSON."""
        value = coerce_value(
            {"b": 1, "a": 2}, LogicalType(LogicalKind.JSON), column="j", engine="postgres"
        )
        assert value == '{"a": 2, "b": 1}'

    def test_binary_is_passed_through_as_bytes(self) -> None:
        """A bytea column arrives as bytes and stays bytes."""
        assert (
            coerce_value(
                bytearray(b"ab"), LogicalType(LogicalKind.BINARY), column="b", engine="postgres"
            )
            == b"ab"
        )

    def test_null_stays_null_in_every_kind(self) -> None:
        """NULL is NULL, whatever the column holds."""
        for kind in LogicalKind:
            assert (
                coerce_value(None, LogicalType(kind, 18, 2), column="c", engine="postgres") is None
            )


class TestBatchesWithFakeDriver:
    """The batch builder, driven end to end."""

    def build(self, columns: list[FakeColumn], engine: str = "postgres") -> Any:
        """A connector over one fake table with the given columns."""
        table = FakeTable(name="t", columns=columns, schema="public")
        server = FakeServer(engine=engine, tables=[table])
        driver = FakeDriver(engine, server=server)
        profile = ConnectionProfile(engine=engine, host="h", database="d", user="u")
        from omni.connectors.dbapi import DbapiConnector

        return DbapiConnector(profile=profile, dialect=DIALECTS[engine], driver=driver)

    def test_a_value_that_needs_more_scale_fails_the_batch(self) -> None:
        """A driver value wider than the declared column is a typed error."""
        connector = self.build(
            [
                FakeColumn(
                    "amount",
                    "1700",
                    [Decimal("1.567")],
                    precision=18,
                    scale=2,
                    type_name="numeric(18,2)",
                )
            ]
        )
        with pytest.raises(DecimalPrecisionError):
            list(connector.batches("SELECT amount FROM t"))

    def test_an_undeclared_decimal_is_shaped_from_the_first_batch(self) -> None:
        """With no declared shape, the batch's own digits decide it, exactly."""
        connector = self.build(
            [FakeColumn("amount", "1700", [Decimal("1.10"), Decimal("22.25")], type_name="numeric")]
        )
        batch = next(iter(connector.batches("SELECT amount FROM t")))
        field_type = batch.schema.field("amount").type
        assert (field_type.precision, field_type.scale) == (4, 2)
        assert batch.column("amount").to_pylist() == [Decimal("1.10"), Decimal("22.25")]

    def test_a_later_batch_wider_than_the_pinned_shape_is_refused(self) -> None:
        """The schema is pinned, so a wider value is reported instead of changing it."""
        connector = self.build(
            [
                FakeColumn(
                    "amount",
                    "1700",
                    [Decimal("1.10"), Decimal("2.25"), Decimal("3.333")],
                    type_name="numeric",
                )
            ]
        )
        batches = connector.batches("SELECT amount FROM t", batch_size=1)
        next(batches)
        next(batches)
        with pytest.raises(DecimalPrecisionError):
            next(batches)

    def test_a_45_digit_decimal_is_held_exactly(self) -> None:
        """Beyond decimal128 there is decimal256, and the digits survive."""
        wide = Decimal("1234567890123456789012345678901234567890123.45")
        connector = self.build([FakeColumn("amount", "1700", [wide], type_name="numeric")])
        batch = next(iter(connector.batches("SELECT amount FROM t")))
        assert pa.types.is_decimal256(batch.schema.field("amount").type)
        assert batch.column("amount").to_pylist() == [wide]

    def test_an_all_null_column_is_a_null_column(self) -> None:
        """A column the source names but never fills stays null."""
        connector = self.build([FakeColumn("memo", "", [None, None], type_name="")])
        batch = next(iter(connector.batches("SELECT memo FROM t")))
        assert str(batch.schema.field("memo").type) == "null"

    def test_a_column_with_no_type_name_is_read_from_its_values(self) -> None:
        """When the driver names no type, the first value decides the kind."""
        connector = self.build([FakeColumn("c", "", [1, 2, 3], type_name="")])
        batch = next(iter(connector.batches("SELECT c FROM t")))
        assert str(batch.schema.field("c").type) == "int64"


@pytest.fixture(autouse=True)
def licensed_connectors() -> Iterator[None]:
    """These tests read through a guard that grants the feature; the guard has its own file."""
    with using_guard(DatabaseImportGuard.unrestricted()):
        yield
