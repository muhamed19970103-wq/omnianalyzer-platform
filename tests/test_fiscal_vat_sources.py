"""اكتشاف مصادر مطابقة ض.ق.م من جداول المشروع: قواعد مكتوبة، ورفض واضح.

الاكتشاف بيوزّع الجداول على تلات أدوار (دفاتر، إقرار، فواتير) من أسماء الجداول
والأعمدة. الاختبارات بتثبت الحاجتين اللي بيهم: إنه بيلاقي التلاتة لما يكونوا
موجودين بأسمائهم الحقيقية، وإنه **بيرفض** ويقول الناقص لما يبقى مش متأكد —
مش بيخمّن عشان يكمل العدد.
"""

from __future__ import annotations

import duckdb
import pytest

from omni.fiscal.vat_sources import (
    TableProfile,
    detect_sources,
    normalise,
    propose_sources,
    role_of,
)

PERIODS = ("2026-01", "2026-02", "2026-03")


def _vat_table(connection: duckdb.DuckDBPyConnection, name: str, vat: str = "vat") -> None:
    """جدول فاتورة واقعي: فترة، حساب، صافي، وضريبة."""
    connection.execute(
        f'CREATE TABLE "{name}" ("period" VARCHAR, "account" VARCHAR, "net" DOUBLE, "{vat}" DOUBLE)'
    )
    for index, period in enumerate(PERIODS):
        connection.execute(
            f'INSERT INTO "{name}" VALUES (?, ?, ?, ?)',  # noqa: S608 - الاسم من الاختبار
            (period, f"حساب {index}", 1000.0, 140.0),
        )


def _three(connection: duckdb.DuckDBPyConnection) -> None:
    _vat_table(connection, "ledger_2026")
    _vat_table(connection, "vat_return_2026")
    _vat_table(connection, "sales_invoices")


def test_three_named_tables_are_assigned_to_their_own_roles() -> None:
    """تلات جداول بأسماء واضحة: كل واحد بيروح دوره، والعمودين بيتحددوا."""
    connection = duckdb.connect()
    _three(connection)
    proposal = detect_sources(connection)

    assert proposal.is_complete
    assert {item.role for item in proposal.chosen} == {"ledger", "return", "invoices"}
    for role in ("ledger", "return", "invoices"):
        chosen = proposal.choice(role)
        assert chosen is not None
        assert chosen.period_column == "period"
        assert chosen.vat_column == "vat"
    assert proposal.choice("return").table == "vat_return_2026"


def test_arabic_table_names_are_understood() -> None:
    """نفس الحاجة بأسماء عربي: «الدفاتر»، «إقرار ض.ق.م»، «فواتير المبيعات»."""
    connection = duckdb.connect()
    for name in ("الدفاتر", "إقرار ض.ق.م", "فواتير المبيعات"):
        connection.execute(
            f'CREATE TABLE "{name}" ("الفترة" VARCHAR, "الإجمالي" DOUBLE, "الضريبة" DOUBLE)'
        )
        for period in PERIODS:
            connection.execute(f'INSERT INTO "{name}" VALUES (?, ?, ?)', (period, 1000.0, 140.0))  # noqa: S608
    proposal = detect_sources(connection)

    assert proposal.is_complete
    assert proposal.choice("ledger").table == "الدفاتر"
    assert proposal.choice("return").table == "إقرار ض.ق.م"
    assert proposal.choice("invoices").table == "فواتير المبيعات"
    assert proposal.choice("ledger").period_column == "الفترة"
    assert proposal.choice("ledger").vat_column == "الضريبة"


def test_a_missing_role_is_named_and_nothing_is_invented() -> None:
    """مفيش إقرار: الاكتشاف بيقول إن الإقرار ناقص، ومش بيحط مكانه أي جدول."""
    connection = duckdb.connect()
    _vat_table(connection, "ledger_2026")
    _vat_table(connection, "sales_invoices")
    proposal = detect_sources(connection)

    assert not proposal.is_complete
    assert proposal.choice("return") is None
    assert proposal.problem("return") == "missing"
    assert proposal.problem("ledger") is None
    assert {item.role for item in proposal.chosen} == {"ledger", "invoices"}


def test_two_tables_for_one_role_are_refused_not_picked() -> None:
    """فاتورة مبيعات وفاتورة مشتريات: الاتنين «فواتير»، والاكتشاف ما بيختارش."""
    connection = duckdb.connect()
    _vat_table(connection, "ledger_2026")
    _vat_table(connection, "vat_return_2026")
    _vat_table(connection, "sales_invoices")
    _vat_table(connection, "purchase_invoices")
    proposal = detect_sources(connection)

    assert not proposal.is_complete
    assert proposal.problem("invoices") == "ambiguous"
    assert proposal.choice("invoices") is None
    # الاتنين معروضين للاختيار اليدوي، مش مسقطين.
    assert {item.table for item in proposal.candidates_for("invoices")} == {
        "sales_invoices",
        "purchase_invoices",
    }


def test_a_total_including_vat_is_not_the_vat_column() -> None:
    """«الإجمالي شامل الضريبة» مش عمود ضريبة — الجدول بيتساب مش بيتخمّن."""
    connection = duckdb.connect()
    connection.execute(
        'CREATE TABLE "vat_return_2026" ("period" VARCHAR, "total_including_vat" DOUBLE)'
    )
    for period in PERIODS:
        connection.execute('INSERT INTO "vat_return_2026" VALUES (?, ?)', (period, 1140.0))
    proposal = detect_sources(connection)

    assert proposal.problem("return") == "missing"


def test_a_table_without_a_role_word_is_a_candidate_only_for_the_hand() -> None:
    """جدول فيه فترة وضريبة واسمه «data»: ما بيتحطش في دور لوحده."""
    connection = duckdb.connect()
    _vat_table(connection, "data")
    proposal = detect_sources(connection)

    assert not proposal.is_complete
    assert proposal.candidates == ()
    assert {role for role, _ in proposal.problems} == {"ledger", "return", "invoices"}


def test_a_text_vat_number_is_not_an_amount() -> None:
    """عمود اسمه «الرقم الضريبي» نص، مش مبلغ ضريبة."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "sales_invoices" ("period" VARCHAR, "vat_number" VARCHAR)')
    for period in PERIODS:
        connection.execute('INSERT INTO "sales_invoices" VALUES (?, ?)', (period, "100-200-300"))
    proposal = detect_sources(connection)

    assert proposal.problem("invoices") == "missing"


def test_a_date_column_is_a_period_and_a_long_id_is_not() -> None:
    """عمود تاريخ بيتجمّع عليه بالشهر، وعمود فيه أرقام كتير مش فترة."""
    connection = duckdb.connect()
    connection.execute(
        'CREATE TABLE "sales_invoices" ("invoice_date" DATE, "vat" DOUBLE, "line_id" BIGINT)'
    )
    connection.execute(
        "INSERT INTO \"sales_invoices\" VALUES (DATE '2026-01-04', 140.0, 1), "
        "(DATE '2026-02-05', 140.0, 2), (DATE '2026-03-06', 140.0, 3)"
    )
    proposal = detect_sources(connection)

    chosen = proposal.choice("invoices")
    assert chosen is not None
    assert chosen.period_column == "invoice_date"


def test_an_empty_table_is_not_a_source() -> None:
    """جدول فاضي ما ينفعش مصدر: مطابقة على صفر صفوف مش مطابقة."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "vat_return_2026" ("period" VARCHAR, "vat" DOUBLE)')
    proposal = detect_sources(connection)

    assert proposal.problem("return") == "missing"


def test_the_excluded_view_is_skipped() -> None:
    """العرض المؤقت اللي الشاشة بتعمله مش مصدر تاني — بيتستبعد بالاسم."""
    connection = duckdb.connect()
    _three(connection)
    connection.execute('CREATE VIEW "_alias" AS SELECT period, net, vat FROM "ledger_2026"')
    proposal = detect_sources(connection, exclude=("_alias",))

    assert proposal.is_complete
    assert proposal.choice("ledger").table == "ledger_2026"


@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("ledger_2026", "ledger"),
        ("GL_2026", "ledger"),
        ("journal", "ledger"),
        ("vat_return_2026", "return"),
        ("إقرار ض.ق.م", "return"),
        ("sales_invoices", "invoices"),
        ("فواتير المبيعات", "invoices"),
        ("single_table", None),
        ("invoice_return", None),
        ("data", None),
    ],
)
def test_role_words_are_matched_as_words(name: str, role: str | None) -> None:
    """«gl» بتتطابق كلمة، مش جوه «single»، والاسم بدورين ما بيتحسمش."""
    assert role_of(name) == role


def test_normalise_unifies_hamza_and_taa_marbuta() -> None:
    """«إقرار» و«اقرار» و«ضريبة» و«ضريبه» نفس الشكل للمقارنة."""
    assert normalise("إقرار") == normalise("اقرار")
    assert normalise("ضريبة") == normalise("ضريبه")
    assert normalise("VAT_Return") == "vat return"


def test_profiles_without_period_or_vat_are_dropped() -> None:
    """جدول فيه اسم دور بس من غير عمود ضريبة: ما بيتحولش لمصدر."""
    proposal = propose_sources(
        [
            TableProfile(name="ledger_2026", period_columns=("period",), vat_columns=(), rows=9),
            TableProfile(name="vat_return_2026", period_columns=(), vat_columns=("vat",), rows=9),
        ]
    )
    assert proposal.candidates == ()
    assert not proposal.is_complete
