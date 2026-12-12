"""الانحدارات اللي البوابة قاستها في 2026-12-12، كل واحد بتست بيسقط قبل الإصلاح.

كل تست هنا بيقيس رقم أو حالة محمد بيشوفها: تاريخ بيروح فراغ، نسبة إهلاك مضروبة
في ١٠٠، عملة بخانتين غلط، مبلغ بيوقف الاستيراد، قرش ضايع في تقسيم سالب،
إجمالي مش مساوي لمجموع صفوفه، واسم عمود بيتحول SQL.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import polars as pl
import pyarrow as pa
import pytest
from typer.testing import CliRunner

from omni.analysis.profile import profile_frame
from omni.assurance.depreciation import Asset, _rate, monthly_rate
from omni.branding.catalog import t
from omni.branding.counts import count_of
from omni.branding.money import money_text
from omni.cli.main import app
from omni.core.sql_ident import quote_name
from omni.fiscal.vat import INVOICES, LEDGER, RETURN, VatDoc, reconcile_three_way
from omni.format.numbers import (
    CURRENCY_MINOR_UNITS,
    MAX_COLUMN_PLACES,
    column_places,
    number_text,
)
from omni.imports import ImportRequest, preview
from omni.ingest.infer import ColumnKind, ColumnProfile, build_array
from omni.ingest.locale import detect_locale
from omni.storage.columnar import write_parquet
from omni.values.money import CURRENCIES, EGP, Money

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- MONEY-10: date cells
def test_a_date_cell_in_a_datetime_column_keeps_its_midnight() -> None:
    """عمود فيه وقت وتاريخ: التاريخ بيتحوّل منتصف الليل، مش فراغ."""
    values = ["2026-01-15", "2026-01-16 10:30", "2026-01-17"]
    locale, _ratio = detect_locale(values)
    profile = ColumnProfile(
        name="when", kind=ColumnKind.DATETIME, confidence=1.0, sampled=3, matched=3, locale="en"
    )
    array = build_array(values, profile, locale)

    assert array.type == pa.timestamp("us")
    stamps = array.to_pylist()
    # a spreadsheet holds naive stamps, which is what the export writes
    expected = [
        datetime(2026, 1, 15, 0, 0),  # noqa: DTZ001
        datetime(2026, 1, 16, 10, 30),  # noqa: DTZ001
        datetime(2026, 1, 17, 0, 0),  # noqa: DTZ001
    ]
    assert stamps == expected
    assert None not in stamps


# ---------------------------------------------------------------- depreciation: a rate of «1»
def test_a_rate_of_one_is_one_percent_not_a_hundred() -> None:
    """أصل 120,000 ونسبة «1» بيتهلك 100 في الشهر، مش 10,000."""
    assert _rate("1") == Decimal("0.01")
    asset = Asset(
        asset_id="A1",
        cost=Decimal("120000"),
        useful_life_months=60,
        acquired_on=date(2026, 1, 1),
        rate=_rate("1"),
        rate_is_annual=True,
    )

    charge = (Decimal("120000") * monthly_rate(asset)).quantize(Decimal("0.01"))
    assert charge == Decimal("100.00")


# ---------------------------------------------------------------- MONEY-4: currency places
def test_a_three_decimal_currency_is_not_shown_with_two() -> None:
    assert money_text(Decimal("1234.567"), "KWD") == "1,234.567"
    assert money_text(Decimal("1234.567"), "BHD") == "1,234.567"
    assert money_text(Decimal("1234.567"), "OMR") == "1,234.567"


def test_the_yen_has_no_decimals() -> None:
    assert money_text(Decimal("1234"), "JPY") == "1,234"
    assert money_text(Decimal("1234.4"), "JPY") == "1,234"


def test_the_display_table_agrees_with_the_currency_objects() -> None:
    """جدول خانات العرض في طبقة التنسيق لازم يطابق تعريف العملة نفسه."""
    assert {code: c.minor_units for code, c in CURRENCIES.items()} == CURRENCY_MINOR_UNITS


def test_a_pound_still_has_two() -> None:
    assert money_text(Decimal("1234.567"), "EGP") == "1,234.57"


# ---------------------------------------------------------------- MONEY-5: a 13-digit amount
def test_an_amount_of_thirteen_digits_does_not_fail_the_import() -> None:
    values = ["1,234,567,890,123.45"]
    locale, _ratio = detect_locale(values)
    profile = ColumnProfile(
        name="amount", kind=ColumnKind.DECIMAL, confidence=1.0, sampled=1, matched=1, locale="en"
    )
    array = build_array(values, profile, locale)

    assert array.type.precision >= 20
    assert array.to_pylist() == [Decimal("1234567890123.450000")]


# ---------------------------------------------------------------- MONEY-6: negative split
def test_splitting_a_negative_amount_keeps_every_piastre() -> None:
    parts = Money(Decimal("-100.00"), EGP).allocate([1, 1, 1])

    assert sum(part.amount for part in parts) == Decimal("-100.00")
    assert [part.amount for part in parts] == [
        Decimal("-33.34"),
        Decimal("-33.33"),
        Decimal("-33.33"),
    ]


# ---------------------------------------------------------------- MONEY-7: the grand total
def test_the_vat_total_is_the_sum_of_its_periods() -> None:
    """تلات فترات كل واحدة 140.004: الإجمالي = مجموع الفترات بالحرف."""
    periods = ["2026-01", "2026-02", "2026-03"]
    docs = {
        name: [
            VatDoc(period, net=Decimal("1000"), vat=Decimal("140.004"), count=1)
            for period in periods
        ]
        for name in (LEDGER, RETURN, INVOICES)
    }

    result = reconcile_three_way(docs[LEDGER], docs[RETURN], docs[INVOICES])

    for name, total in result.totals.items():
        assert total == sum(period.totals[name] for period in result.periods), name
    assert result.totals[LEDGER] == Decimal("420.00")


# ---------------------------------------------------------------- numbers: no false zero
def test_a_value_needing_more_than_the_column_cap_is_not_shown_as_zero() -> None:
    """0.0000001 محتاجة سبع خانات: بتاخدها، ومش بتتعرض «0.000000»."""
    places = column_places([Decimal("0.0000001")])

    assert places > MAX_COLUMN_PLACES
    assert number_text(Decimal("0.0000001"), "number", places=places, min_places=2) == "0.0000001"


def test_an_explicit_places_value_still_shows_a_real_number() -> None:
    assert number_text(Decimal("0.0000001"), "number", places=2, min_places=2) == "0.0000001"


# ---------------------------------------------------------------- SQL injection: the screen path
def test_a_column_name_from_a_file_cannot_carry_sql() -> None:
    """نفس شكل جملة شاشة ض.ق.م: الاسم بين حرفي تنصيص بيتضاعف، فمش بيهرب."""
    hostile = 'ضريبة") , (SELECT 1) AS leak, sum("ضريبة'
    quoted = quote_name(hostile)

    assert quoted.count('"') == 2 + hostile.count('"') * 2
    connection = duckdb.connect()
    connection.execute('CREATE TABLE t ("ضريبة" DOUBLE)')
    connection.execute("INSERT INTO t VALUES (10.0)")
    period = quote_name("month")
    query = (  # the names are quoted, that is the point of the test
        f"SELECT {period}, SUM({quoted}) FROM {quote_name('t')} GROUP BY 1 ORDER BY 1"  # noqa: S608
    )
    with pytest.raises(duckdb.Error):
        # العمود المشوّه مش موجود، فالقراءة بتفشل بدل ما تنفّذ استعلام تاني
        connection.execute(query)


# ------------------------------------------- A5/A6: preview and table agree
def _preview_values(tmp_path, body: str) -> list[tuple]:
    path = tmp_path / "numbers.csv"
    path.write_text(body, encoding="utf-8")
    return list(preview(ImportRequest(path, "t"), limit=10).rows)


def test_a_four_digit_comma_tail_is_a_decimal_comma(tmp_path) -> None:
    """«48,5678» عشرية: أربع منازل مش مجموعة آلاف، فالقيمة 48.5678."""
    rows = _preview_values(tmp_path, "a;b\n48,5678;1\n50,1234;2\n")

    assert [row[0] for row in rows] == [Decimal("48.5678"), Decimal("50.1234")]


def test_a_lone_point_is_decimal_in_the_preview_too(tmp_path) -> None:
    """«1.234» عشرية في المعاينة زي الجدول — القيمة 1.234، مش 1234."""
    rows = _preview_values(tmp_path, "a;b\n1.234;x\n12.500;y\n")

    assert [row[0] for row in rows] == [Decimal("1.234"), Decimal("12.500")]


def test_three_digits_is_the_only_thousands_tail(tmp_path) -> None:
    """«1,234» آلاف (تلات منازل بالظبط)، و«900,00» عشرية — القاعدة على العمود كله."""
    rows = _preview_values(tmp_path, "a;b\n900,00;x\n1.234,50;y\n")
    assert [row[0] for row in rows] == [Decimal("900.00"), Decimal("1234.50")]

    thousands = _preview_values(tmp_path, "a;b\n1,234;x\n12,500;y\n")
    assert [row[0] for row in thousands] == [Decimal("1234"), Decimal("12500")]


# ---------------------------------------------------------------- AR-25/26/27: the words on screen
def test_the_assurance_summary_counts_its_nouns() -> None:
    """«3 قاعدة» و«5 خطأ» بقوا «3 قواعد» و«5 أخطاء»؛ والمفرد والمثنى كمان."""
    one = t(
        "shell.assurance.summary",
        total=count_of(1, "shell.assurance.noun.result", latin=True),
        errors=count_of(1, "shell.assurance.noun.error", latin=True),
        warnings=count_of(0, "shell.assurance.noun.warning", latin=True),
        notes=count_of(2, "shell.assurance.noun.note", latin=True),
    )
    assert "نتيجة واحدة" in one
    assert "خطأ واحد" in one
    assert "ملاحظتان" in one

    many = t(
        "shell.assurance.summary",
        total=count_of(3, "shell.assurance.noun.result", latin=True),
        errors=count_of(5, "shell.assurance.noun.error", latin=True),
        warnings=count_of(11, "shell.assurance.noun.warning", latin=True),
        notes=count_of(0, "shell.assurance.noun.note", latin=True),
    )
    assert "3 نتائج" in many
    assert "5 أخطاء" in many
    assert "11 تحذير" in many


def test_version_says_layer_not_printer() -> None:
    source = (ROOT / "src" / "omni" / "cli" / "main.py").read_text(encoding="utf-8")

    assert "الطبقة التجارية" in source
    assert "الطابعة" not in source


def test_a_missing_sheet_says_awraq() -> None:
    source = (ROOT / "src" / "omni" / "imports" / "service.py").read_text(encoding="utf-8")

    assert "الأوراق اللي فيه" in source
    assert "الورقات" not in source


def test_the_table_and_the_preview_read_the_same_number(tmp_path) -> None:
    """نفس الملف: المعاينة والجدول بيدّوا نفس القيمة لكل شكل من الأشكال."""
    body = "a;b\n48,5678;1\n50,1234;2\n900,00;3\n1,234;4\n1.234,50;5\n"
    path = tmp_path / "numbers.csv"
    path.write_text(body, encoding="utf-8")
    shown = [row[0] for row in _preview_values(tmp_path, body)]

    connection = duckdb.connect()
    table = tmp_path / "numbers.parquet"
    write_parquet(connection, source=path, target=table, delimiter=";")
    stored = [row[0] for row in connection.execute(f"SELECT a FROM '{table}'").fetchall()]  # noqa: S608

    assert shown == [Decimal(str(value)) for value in stored]


# --------------------------------------------- DF-213: the safety report
def test_the_safety_report_does_not_claim_zero_on_a_legacy_xls() -> None:
    """ملف .xls اتقرا 11 صف: التقرير ما يقولش «أوراق 0، صفوف 0، أعمدة 0»."""
    fixture = ROOT / "tests" / "fuzz" / "fixtures" / "seed.xls"
    assert fixture.is_file(), fixture
    result = CliRunner().invoke(app, ["ingest", str(fixture)])

    assert "مش معروف" in result.stdout, result.stdout
    assert "أوراق 0، صفوف 0، أعمدة 0" not in result.stdout, result.stdout


# --------------------------------------------- DF-214: profile totals
def test_the_profile_total_is_not_a_float_artifact() -> None:
    """0.1 + 0.2 = 0.3، مش 0.30000000000000004."""
    profile = profile_frame(pl.DataFrame({"x": [0.1, 0.2]}), top=3).to_dict()

    assert profile["profiles"][0]["total"] == "0.3"
    assert profile["profiles"][0]["mean"] == "0.15"
