"""ملف مصدَّر من Excel: المبلغ بيتقرا رقم، والتاريخ بيفضل تاريخ.

العيب اللي الاختبار ده بيحرسه: `"1,250.00"` و`"(900.00)"` (الأقواس = سالب، وده
تصدير Excel العادي) كانوا بيفضلوا نص، فالإجمالي فاضي والارتباط بيقول «يحتاج
عمودين رقميين» والفحص بيرمي. والحل ما ينفعش يكسر التاريخ في نفس القراءة.
"""

from __future__ import annotations

import datetime

import duckdb
import pytest

from omni.imports import ImportRequest, execute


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
    assert kinds["المبلغ"] == "DOUBLE"
    assert connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0] == 4850.5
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
        "اسم العميل,المبلغ\n"
        'شركة النور,"1,250.00"\n'
        "شركة الأمل,غير محدد\n",
    )
    kinds = {row[0]: row[1] for row in connection.execute("DESCRIBE t").fetchall()}
    assert kinds["المبلغ"] == "VARCHAR"
    assert connection.execute('SELECT count(*) FROM t').fetchone()[0] == 2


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
    assert kinds["المبلغ"] == "DOUBLE"
    assert kinds["التاريخ"] == "DATE"
    assert connection.execute('SELECT sum("المبلغ") FROM t').fetchone()[0] == 350.0
