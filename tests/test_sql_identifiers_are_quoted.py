"""اسم عمود جاي من ملف المستخدم ما يقدرش يبقى SQL.

الهيدر في ملف حقيقي فيه مسافات وأقواس ونقطة، وممكن فيه علامة تنصيص. الكود كان
بيحط الاسم بين حرفين تنصيص من غير مضاعفة، فاسم فيه `"` بيقفل المعرّف واللي بعده
بيتنفّذ. التستات دي بتتأكد إن كل مسار بياخد اسم من ملف بيمرّ على دالة واحدة.
"""

from __future__ import annotations

import duckdb
import pytest

from omni.core.sql_ident import quote_name
from omni.reporting.table_report import build_from_table, write_report
from omni.reporting.templates import PROFESSIONS


def test_a_quote_in_a_name_is_doubled_not_ended() -> None:
    """`a"b` بيبقى `"a""b"`: معرّف واحد، مش معرّف ونص SQL."""
    assert quote_name('a"b') == '"a""b"'
    assert quote_name("المبلغ (ج.م)") == '"المبلغ (ج.م)"'


def test_a_name_that_is_not_a_name_is_refused() -> None:
    """اسم فاضي أو فيه NUL مش اسم عمود."""
    for bad in ("", None, 3, "a\x00b"):
        with pytest.raises(ValueError, match="is not a column name"):
            quote_name(bad)


def test_a_report_is_built_from_a_column_that_carries_a_quote(tmp_path) -> None:
    """العمود اللي فيه `"` بيتقرا، والتقرير بيطلع، ومفيش SQL بيتنفّذ من الاسم."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE t ("المبلغ" DOUBLE, "a""b" DOUBLE)')
    connection.execute("INSERT INTO t VALUES (10.0, 1.0), (20.0, 2.0)")
    target = tmp_path / "report.docx"

    built = build_from_table(connection, "t", template=PROFESSIONS[0], out=target)
    written = write_report(built.report, target)

    assert written.exists()
    assert written.stat().st_size > 0
