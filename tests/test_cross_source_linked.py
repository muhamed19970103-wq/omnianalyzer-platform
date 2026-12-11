"""سجل واحد مترابط: نفس الشركة من إكسل وPDF وقاعدة بيانات في صف واحد.

الشاشة القديمة بتحط مصدرين جنب بعض؛ اللي بيتقاس هنا إن الكيان الواحد بيطلع صف
واحد مهما كان عدد المصادر، وإن كل قيمة فيه معاها الملف والمكان اللي اتقرأت منه،
وإن الاختلاف بيتعلّم بدل ما يتخفي.
"""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from omni.analysis.cross_source.linked import (
    LINK_DIFFERS,
    LINK_ONLY_ONE,
    LINK_SAME,
    LinkedSource,
    link_sources,
)
from omni.analysis.cross_source.records import SourceKind
from omni.core.exceptions import OmniValueError

NILE = "شركة النيل للتجارة"
NILE_TAX = "310123456700003"
DELTA = "شركة الدلتا للشحن"
DELTA_TAX = "310999888777666"


@pytest.fixture
def connection() -> duckdb.DuckDBPyConnection:
    """اتصال فيه تلات عروض: إكسل، وPDF (بعمود صفحة)، وقاعدة بيانات."""
    opened = duckdb.connect()
    opened.execute("CREATE TABLE excel_sales (name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2))")
    opened.execute("INSERT INTO excel_sales VALUES (?, ?, ?)", [NILE, NILE_TAX, Decimal("410.40")])
    opened.execute("INSERT INTO excel_sales VALUES (?, ?, ?)", [DELTA, DELTA_TAX, Decimal("75.00")])
    opened.execute(
        "CREATE TABLE pdf_invoice ("
        "name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2), page INTEGER)"
    )
    opened.execute(
        "INSERT INTO pdf_invoice VALUES (?, ?, ?, ?)", [NILE, NILE_TAX, Decimal("410.40"), 3]
    )
    opened.execute(
        "CREATE TABLE db_ledger (name VARCHAR, tax_id VARCHAR, amount DECIMAL(12,2), ref VARCHAR)"
    )
    opened.execute(
        "INSERT INTO db_ledger VALUES (?, ?, ?, ?)", [NILE, NILE_TAX, Decimal("410.40"), "INV-77"]
    )
    return opened


def _sources() -> tuple[LinkedSource, ...]:
    """التلات مصادر زي ما الشاشة بتختارها."""
    return (
        LinkedSource(
            label="sales.xlsx", view="excel_sales", amount_column="amount", kind=SourceKind.EXCEL
        ),
        LinkedSource(
            label="invoice.pdf",
            view="pdf_invoice",
            amount_column="amount",
            kind=SourceKind.PDF,
            location_column="page",
        ),
        LinkedSource(
            label="ledger.db",
            view="db_ledger",
            amount_column="amount",
            key_column="ref",
            kind=SourceKind.DATABASE,
        ),
    )


def test_the_same_company_from_three_sources_is_one_row(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    """النيل ظهر في التلات مصادر: صف واحد، مش تلاتة ولا صفين."""
    linked = link_sources(connection, _sources())
    nile = [row for row in linked.rows if row.values_of("tax_id")]
    matched = [row for row in nile if len(row.members) == 3]
    assert len(matched) == 1, [row.to_dict() for row in linked.rows]
    assert matched[0].state == LINK_SAME
    assert set(linked.sources) == {"sales.xlsx", "invoice.pdf", "ledger.db"}
    assert linked.records == 4


def test_every_value_carries_the_file_and_the_place_it_was_read_from(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    """قيمة الاسم من PDF لازم تقول «invoice.pdf» و«3»، مش تبقى نص سايب."""
    linked = link_sources(connection, _sources())
    row = next(row for row in linked.rows if len(row.members) == 3)
    names = row.values_of("name")
    assert {item.source for item in names} == {"sales.xlsx", "invoice.pdf", "ledger.db"}
    from_pdf = next(item for item in names if item.source == "invoice.pdf")
    assert from_pdf.location == "3"
    assert from_pdf.value == NILE


def test_a_disagreeing_name_is_marked_and_both_values_stay(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    """اسم مكتوب غير التاني: الحقل يتعلّم، والقيمتين يفضلوا بمصدرهم."""
    connection.execute(
        "INSERT INTO db_ledger VALUES (?, ?, ?, ?)",
        ["النيل للتجارة", NILE_TAX, Decimal("410.40"), "INV-78"],
    )
    linked = link_sources(connection, _sources())
    row = next(row for row in linked.rows if len(row.members) >= 3)
    assert "name" in row.conflicts
    assert row.state == LINK_DIFFERS
    assert {item.value for item in row.values_of("name")} == {NILE, "النيل للتجارة"}


def test_two_companies_never_become_one_row(connection: duckdb.DuckDBPyConnection) -> None:
    """الشركتين مختلفتين في الرقم الضريبي: صفين، مهما اتشابهت الأسماء."""
    linked = link_sources(connection, _sources())
    rows = {row.values_of("tax_id")[0].value for row in linked.rows if row.values_of("tax_id")}
    assert rows == {NILE_TAX, DELTA_TAX}
    delta = next(row for row in linked.rows if row.values_of("tax_id")[0].value == DELTA_TAX)
    assert delta.state == LINK_ONLY_ONE


def test_the_amounts_report_the_difference(connection: duckdb.DuckDBPyConnection) -> None:
    """مبلغ 400 في الدفتر و410.40 في الفاتورة: الفرق 10.40، والحالة «بتختلف»."""
    connection.execute(
        "INSERT INTO db_ledger VALUES (?, ?, ?, ?)", [NILE, NILE_TAX, Decimal("400.00"), "INV-79"]
    )
    linked = link_sources(connection, _sources())
    row = next(row for row in linked.rows if len(row.members) >= 3)
    assert row.difference == Decimal("10.40")
    assert row.state == LINK_DIFFERS
    assert "amount" in row.conflicts


def test_three_views_of_one_kind_are_still_three_sources(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    """تلات عروض في نفس الاتصال كلها «قاعدة بيانات»: تلات مصادر، مش واحد."""
    sources = tuple(
        LinkedSource(label=source.label, view=source.view, amount_column="amount")
        for source in _sources()
    )
    linked = link_sources(connection, sources)
    nile = next(row for row in linked.rows if len(row.members) == 3)
    assert nile.state != LINK_ONLY_ONE


def test_one_source_links_on_its_own(connection: duckdb.DuckDBPyConnection) -> None:
    """مصدر واحد شغال: الصفوف بتطلع، وكلها «مصدر واحد» مش «متطابقة»."""
    linked = link_sources(connection, (_sources()[0],))
    assert linked.entities == 2
    assert all(row.state == LINK_ONLY_ONE for row in linked.rows)


def test_no_source_is_a_typed_error(connection: duckdb.DuckDBPyConnection) -> None:
    """مفيش مصدر = خطأ بكود، مش جدول فاضي بيتقرا «مفيش كيانات»."""
    with pytest.raises(OmniValueError) as caught:
        link_sources(connection, ())
    assert caught.value.code == "OMNI-XSRC-010"


def test_a_value_carries_the_warnings_of_the_row_it_was_read_from() -> None:
    """قيمة في وضع السجل بتحمل تحذير المحوّل، مش بتتكتب من غير ما حد يشوفه.

    السجل كان بياخد تقرير المحوّل ويحطّه في `_`، فصف فيه عمود مش مفهوم كان
    بيوصل كرقم نضيف. التحذير بقى على القيمة نفسها، والشاشة بتعدّه لكل مصدر.
    """
    connection = duckdb.connect()
    connection.execute(
        'CREATE TABLE "sales" ("name" VARCHAR, "amount" DECIMAL(12,2), "خانة غريبة" VARCHAR)'
    )
    connection.execute(
        'INSERT INTO "sales" VALUES (?, ?, ?)', ["شركة النيل", Decimal("410.40"), "x"]
    )

    linked = link_sources(
        connection,
        (LinkedSource(label="sales", view="sales", amount_column="amount"),),
    )
    warnings = {
        warning for row in linked.rows for value in row.values for warning in value.warnings
    }

    assert any(warning.startswith("unmapped:") for warning in warnings)
