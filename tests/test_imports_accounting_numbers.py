"""ملف مصدَّر من Excel: المبلغ بيتقرا رقم، والتاريخ بيفضل تاريخ.

العيب اللي الاختبار ده بيحرسه: `"1,250.00"` و`"(900.00)"` (الأقواس = سالب، وده
تصدير Excel العادي) كانوا بيفضلوا نص، فالإجمالي فاضي والارتباط بيقول «يحتاج
عمودين رقميين» والفحص بيرمي. والحل ما ينفعش يكسر التاريخ في نفس القراءة.
"""

from __future__ import annotations

import datetime

import duckdb

from omni.imports import ImportRequest, execute
from omni.imports.service import preview


def _table(tmp_path, rows: str) -> duckdb.DuckDBPyConnection:
    path = tmp_path / "عميل.csv"
    path.write_text(rows, encoding="utf-8")
    connection = duckdb.connect()
    execute(ImportRequest(path, "t"), connection)
    return connection


def test_a_thousands_separator_and_parentheses_become_a_number(tmp_path) -> None:
    """الفواصل والأقواس بتتحوّل لرقم، والمجموع بيتحسب."""
    connection = _table(
        tmp_path,
        "كود العميل,اسم العميل,المبلغ,التاريخ\n"
        'C-001,شركة النور,"1,250.00",2026-01-05\n'
        'C-002,شركة الأمل,"(900.00)",2026-01-06\n'
        'C-001,شركة النور,"1,250.00",2026-01-05\n'
        'C-003,مؤسسة النيل,"3,400.50",2026-01-07\n'
        'C-004,شركة الدلتا,"(150.00)",2026-01-08\n',
    )
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    # الفلوس DECIMAL بمنزلتين زي الملف، مش DOUBLE: مجموعها لازم يطلع 4850.50 بالظبط.
    assert kinds["المبلغ"] == "DECIMAL(38,2)"
    assert str(connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0]) == "4850.50"
    assert connection.execute('SELECT count(*) FROM t WHERE "المبلغ" < 0').fetchone()[0] == 2


def test_the_date_column_is_still_a_date(tmp_path) -> None:
    """التاريخ بيفضل DATE بعد التعديل — مش يتحوّل نص."""
    connection = _table(
        tmp_path,
        "اسم العميل,المبلغ,التاريخ\n"
        'شركة النور,"1,250.00",2026-01-05\n'
        'شركة الأمل,"(900.00)",2026-01-06\n',
    )
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    assert kinds["التاريخ"] == "DATE"
    first = connection.execute('SELECT min("التاريخ") FROM t').fetchone()[0]
    assert first == datetime.date(2026, 1, 5)


def test_a_column_with_one_note_stays_text(tmp_path) -> None:
    """عمود فيه قيمة واحدة مش رقم يفضل نص: مفيش تخمين على بيانات حد."""
    connection = _table(
        tmp_path,
        'اسم العميل,المبلغ\nشركة النور,"1,250.00"\nشركة الأمل,غير محدد\n',
    )
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    assert kinds["المبلغ"] == "VARCHAR"
    assert connection.execute("SELECT count(*) FROM t").fetchone()[0] == 2


def test_the_parquet_path_types_the_same_column_the_same_way(tmp_path) -> None:
    """نفس الملف من مسار الـparquet (اللي النافذة بتاخده) بيطلع بنفس الأنواع."""
    path = tmp_path / "عميل.csv"
    path.write_text(
        "كود العميل,اسم العميل,المبلغ,التاريخ\n"
        'C-001,شركة النور,"1,250.00",2026-01-05\n'
        'C-002,شركة الأمل,"(900.00)",2026-01-06\n',
        encoding="utf-8",
    )
    connection = duckdb.connect()
    execute(ImportRequest(path, "t"), connection, storage=tmp_path / "store")
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    assert kinds["المبلغ"] == "DECIMAL(38,2)"
    assert kinds["التاريخ"] == "DATE"
    assert str(connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0]) == "350.00"


class TestImportedAmountsStayExact:
    """المبالغ بتتقرا DECIMAL بمقياس الملف، مش DOUBLE.

    العيب المقاس على ٢٠٠ ألف صف بقيمة 0.07: المجموع كان 13999.999999963004 بدل
    14000.00، وكل تقرير مبني على الاستيراد كان بيورث الغلط.
    """

    def test_a_column_of_cents_totals_exactly(self, tmp_path) -> None:
        """٢٠٠٠ صف × 0.07 = 140.00 بالظبط، والنوع DECIMAL(38,2)."""
        rows = "بند,المبلغ\n" + "".join(f"B{i},0.07\n" for i in range(2000))
        connection = _table(tmp_path, rows)
        kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}

        assert kinds["المبلغ"] == "DECIMAL(38,2)"
        assert str(connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0]) == "140.00"

    def test_the_scale_comes_from_the_file_not_a_fixed_guess(self, tmp_path) -> None:
        """عمود بثلاث منازل يطلع DECIMAL(38,3): المقياس مقاس مش مفترض."""
        connection = _table(tmp_path, "بند,المبلغ\nA,1.005\nB,2.015\n")
        kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}

        assert kinds["المبلغ"] == "DECIMAL(38,3)"
        assert str(connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0]) == "3.020"

    def test_a_column_with_more_decimals_than_money_falls_back_to_float(self, tmp_path) -> None:
        """عمود فيه دقة أكتر من أي مبلغ حقيقي يفضل DOUBLE بدل ما يتقرّب."""
        connection = _table(tmp_path, "بند,القيمة\nA,1.234567890123456789012345\nB,2.5\n")
        kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}

        assert kinds["القيمة"] == "DOUBLE"


def test_a_parenthesised_thousands_amount_stays_thousands(tmp_path) -> None:
    """«(1,234)» ألف ومئتين وأربعتاشر سالب — مش 1.234 ولا نص.

    القوس في آخر النص كان بيتحسب منزلة عشرية، فالفاصلة كانت بتتقري عشرية:
    المعاينة طلعت -1.234 والجدول DECIMAL(38,3)، و«(1,234,567)» بقى نص.
    وده تصدير إكسل العادي للرصيد الدائن، يعني أي ملف محاسبة.
    """
    rows = 'الاسم,المبلغ\nAli,"(1,234)"\nSara,"(900)"\nNour,"(1,234,567)"\n'
    path = tmp_path / "أرصدة.csv"
    path.write_text(rows, encoding="utf-8")

    shown = preview(ImportRequest(path, "t"))
    assert [row[1] for row in shown.rows] == [-1234, -900, -1234567]

    connection = _table(tmp_path, rows)
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    assert kinds["المبلغ"] == "BIGINT"
    assert connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0] == -1236701
