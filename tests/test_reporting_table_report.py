"""تقرير من الجدول المفتوح: أرقامه هي أرقام الجدول، وعربي جوه الملف.

`build()` بيرفض أي رقم من غير مصدر ببصمة، فالاختبارات دي بتتأكد إن الملف
المصدر بيتعمل فعلًا، وإن الأرقام اللي في التقرير هي نفس أرقام الجدول، وإن
النص العربي موجود **جوه الملف** مش بس إن الملف اتعمل.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

import docx
import duckdb
import pytest

from omni.fiscal.vat import INVOICES, LEDGER, RETURN, Mismatch, PeriodResult, ThreeWayVat
from omni.reporting.table_report import (
    VatEvidence,
    build_from_table,
    numeric_columns,
    write_report,
)
from omni.reporting.templates import PROFESSIONS

TABLE = "مبيعات"

#: علامتا جزيرة اليسار-لليمين اللي التصدير بيلف بيهم كل رقم (RP-54)؛ المقارنة
#: بتشيلهم، لأن اللي بنقيسه هو الرقم مش علامات الاتجاه حواليه.
MARKS = str.maketrans("", "", "\u2066\u2069")


def _connection() -> duckdb.DuckDBPyConnection:
    """جدول فيه نص عربي، مفتاح بديل، عمودين مبالغ، وعمود فاضي."""
    connection = duckdb.connect()
    connection.execute(
        f'CREATE TABLE "{TABLE}" ('
        '"العميل" VARCHAR, "id" BIGINT, "المبلغ" DOUBLE, "الكمية" INTEGER, "فاضي" DOUBLE)'
    )
    for index in range(1, 6):
        # The table is this module's own constant and every value is bound.
        connection.execute(
            f'INSERT INTO "{TABLE}" VALUES (?, ?, ?, ?, ?)',  # noqa: S608
            (f"عميل {index}", index, 100.0 * index, index * 2, None),
        )
    return connection


@pytest.mark.parametrize("template", PROFESSIONS, ids=[item.profession for item in PROFESSIONS])
def test_every_template_exports_a_word_file_with_the_right_numbers(
    template, tmp_path: Path
) -> None:
    """لكل قالب: ملف وورد بيتفتح، وعناوينه عربي، وأرقامه أرقام الجدول."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=template, out=tmp_path / f"{template.profession}.docx"
    )
    written = write_report(built.report, built.path)

    assert written.exists()
    assert written.stat().st_size > 0
    document = docx.Document(str(written))
    headings = [p.text for p in document.paragraphs]
    # العنوان أول سطر في المتن (الورقة بتتعرف من أول نظرة)، والهيدر بيكرره على
    # الصفحات اللي بعدها.
    assert headings[0] == template.title_ar
    assert template.title_ar in document.sections[0].header.paragraphs[0].text
    cells = [
        cell.text.translate(MARKS)
        for table in document.tables
        for row in table.rows
        for cell in row.cells
    ]
    assert "المبلغ · المجموع" in cells
    # المجموع 100+200+300+400+500 = 1500، والأقل 100، والأكبر 500.
    # عمود المبلغ فلوس، فالصيغة بخانتين (قرار محمد: أي وحدة عملة = خانتين).
    assert "1,500.00" in cells
    assert "100.00" in cells
    assert "500.00" in cells
    # عمود كله فاضي ما بيطلعش في التقرير خالص.
    assert "فاضي" not in cells
    # القسم كله بيشاور على ملف واحد، فعمود المصدر بيتشال (قرار محمد): سطر
    # القسم فوق بيقول الملف والبصمة، والعمود مكانش بيضيف غير تكرار.
    assert "الجدول المصدر" not in cells
    assert not [cell for cell in cells if "None" in cell]


def test_the_source_file_is_written_and_cited_by_its_digest(tmp_path: Path) -> None:
    """كل رقم مشاور على ملف على القرص، وبصمته هي بصمة الملف فعلًا."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=PROFESSIONS[0], out=tmp_path / "تقرير.docx"
    )

    assert built.source.exists()
    digest = hashlib.sha256(built.source.read_bytes()).hexdigest()
    assert built.sha256 == digest
    assert {ref.sha256 for ref in built.report.sources()} == {digest}


def test_id_and_empty_columns_are_not_summed() -> None:
    """`id` معرّف مش مبلغ، والعمود الفاضي مش عمود."""
    assert numeric_columns(_connection(), TABLE) == ("المبلغ", "الكمية")


def test_a_contiguous_integer_key_is_dropped_even_without_a_name() -> None:
    """عمود 1..n من غير كلمة id: مفتاح بديل، ومجموعه مالوش معنى."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "t" ("المبلغ" DOUBLE, "المرجع" INTEGER)')
    for index in range(1, 6):
        connection.execute('INSERT INTO "t" VALUES (?, ?)', (100.0 * index, index))

    assert numeric_columns(connection, "t") == ("المبلغ",)


def test_a_small_amount_column_that_happens_to_be_distinct_is_kept() -> None:
    """خمس قيم مختلفة مش دليل إن العمود معرّف: مبالغ كتير بتبقى كلها مختلفة."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "t" ("المبلغ" DOUBLE)')
    for amount in (10.0, 20.0, 30.0, 40.0, 50.0):
        connection.execute('INSERT INTO "t" VALUES (?)', (amount,))

    assert numeric_columns(connection, "t") == ("المبلغ",)


def test_numbers_are_written_as_the_reader_writes_them(tmp_path: Path) -> None:
    """1500 مش 1500.0، والمتوسط بيتقرب لستة أرقام مش لعشرمية طويلة."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=PROFESSIONS[0], out=tmp_path / "تقرير.docx"
    )
    values = [cell.value for cell in built.report.numbers()]

    assert Decimal("1500") in values


def test_the_arabic_heading_reaches_the_html_file_too(tmp_path: Path) -> None:
    """HTML كمان: العناوين عربي والملف RTL."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=PROFESSIONS[0], out=tmp_path / "تقرير.html"
    )
    written = write_report(built.report, built.path)
    text = written.read_text(encoding="utf-8")

    assert 'dir="rtl"' in text
    assert "المبلغ" in text
    assert "1,500.00" in text


def _vat_result() -> PeriodResult:
    """نتيجة مطابقة فيها فترة متطابقة وفترة فيها فرق."""
    same = PeriodResult(
        period="2026-01",
        totals={LEDGER: Decimal("1500"), RETURN: Decimal("1500"), INVOICES: Decimal("1500")},
        counts={LEDGER: 3, RETURN: 1, INVOICES: 3},
        agrees=True,
    )
    differ = PeriodResult(
        period="2026-02",
        totals={LEDGER: Decimal("2000"), RETURN: Decimal("1500"), INVOICES: Decimal("2000")},
        counts={LEDGER: 2, RETURN: 1, INVOICES: 2},
        agrees=False,
    )
    miss = Mismatch(
        index=1,
        period="2026-02",
        left_source=LEDGER,
        right_source=RETURN,
        left_vat=Decimal("2000"),
        right_vat=Decimal("1500"),
        difference=Decimal("500"),
    )
    return ThreeWayVat(periods=(same, differ), mismatches=(miss,), totals={})


def test_the_vat_section_carries_the_reconciliation_numbers(tmp_path: Path) -> None:
    """قسم ض.ق.م بيطبع فترات المطابقة وأرقامها، وسجل المطابقة على القرص ببصمته."""
    connection = _connection()
    evidence = VatEvidence(result=_vat_result(), views=("الدفاتر", "الإقرار", "الفواتير"))
    built = build_from_table(
        connection,
        TABLE,
        template=PROFESSIONS[0],
        out=tmp_path / "تقرير.docx",
        vat=evidence,
    )
    written = write_report(built.report, built.path)

    record = tmp_path / "تقرير-vat.json"
    assert record.exists()
    document = docx.Document(str(written))
    cells = [
        cell.text.translate(MARKS)
        for table in document.tables
        for row in table.rows
        for cell in row.cells
    ]
    assert "2026-01" in cells
    assert "2026-02" in cells
    # أرقام قسم ض.ق.م بتتنسّق في القسم نفسه، مش بصيغة الفلوس دي.
    assert "1,500" in cells
    assert "2,000" in cells
    assert "500" in cells
    assert "الثلاثة متساوية" in cells
    assert "فيها فرق" in cells
    assert {ref.sha256 for ref in built.report.sources()} >= {
        __import__("hashlib").sha256(record.read_bytes()).hexdigest()
    }


def test_no_vat_section_when_the_three_sources_are_not_set(tmp_path: Path) -> None:
    """مفيش مطابقة؟ مفيش قسم خالص — ولا سطر «لا يوجد»."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=PROFESSIONS[0], out=tmp_path / "تقرير.docx"
    )
    written = write_report(built.report, built.path)

    document = docx.Document(str(written))
    text = " ".join(p.text for p in document.paragraphs)
    assert "ض.ق.م" not in text
    assert not (tmp_path / "تقرير-vat.json").exists()


def test_the_report_uses_latin_digits_only(tmp_path: Path) -> None:
    """أرقام التقرير كلها لاتينية: الهوية والجداول والتواريخ، مفيش ٠١٢٣٤٥٦٧٨٩."""
    connection = _connection()
    built = build_from_table(
        connection, TABLE, template=PROFESSIONS[0], out=tmp_path / "تقرير.docx"
    )
    written = write_report(built.report, built.path)

    document = docx.Document(str(written))
    text = "\n".join(
        [p.text for p in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )
    arabic_indic = set("٠١٢٣٤٥٦٧٨٩")
    assert not (arabic_indic & set(text)), sorted(arabic_indic & set(text))
    assert "5 صفوف" in text


def test_a_table_name_with_a_space_and_arabic_is_not_quoted_twice(tmp_path: Path) -> None:
    """اسم جدول فيه مسافة وعربي: التقرير بيطلع، مش Parser Error.

    الشاشة بتدي الاسم منصّص وجاهز للاستعلام، والوحدة بتنصّصه بنفسها، فكان
    الاسم بيتنصّص مرتين وduckdb بيرفضه. الاختبار بيشتغل بالشكل اللي الشاشة
    بتبعته فعلًا: منصّص.
    """
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "مبيعات 2026" ("العميل" VARCHAR, "المبلغ" DOUBLE)')
    connection.execute("INSERT INTO \"مبيعات 2026\" VALUES ('شركة النور للتجارة', 12500.0)")

    built = build_from_table(
        connection, '"مبيعات 2026"', template=PROFESSIONS[0], out=tmp_path / "ar.docx"
    )
    written = write_report(built.report, built.path)

    assert written.exists()
    assert written.stat().st_size > 0
    # نفس الاستدعاء بالاسم من غير تنصيص بيشتغل برضه.
    assert numeric_columns(connection, "مبيعات 2026") == ("المبلغ",)
