"""كشف البنك من الملف لحد المطابقة: المسار كامل، مش قطع منفصلة.

المكتبة كانت مكتوبة ومسجّلة ومحدش بيوصلها. الاختبار ده بيمشي من `preview` و
`execute` — نفس اللي شاشة الاستيراد بتناديه — ويقف على الجدول اللي دخل المشروع،
وبعدين يمرّره لـ`fiscal.bank` عشان يتأكد إن الرصيد الافتتاحي والختامي بيتعرفوا
والحركات بتتطابق. وفيه حالة `1500,00` اللي لازم ترفض في آخر المسار، مش في
تست الوحدة بس.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_bank import CAMT, MT940, OFX_SGML
from omni.fiscal.bank import parse_statement_rows, reconcile
from omni.imports.service import ImportRequest, detect_kind, execute, preview


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _request(path: Path) -> ImportRequest:
    return ImportRequest(path=path, table_name="كشف")


def _table_rows(path: Path) -> tuple[tuple[str, ...], list[dict[str, object]]]:
    """امشِ نفس طريق الشاشة: execute على اتصال، واقرا الجدول اللي دخل."""
    connection = duckdb.connect()
    execute(_request(path), connection)
    cursor = connection.execute('SELECT * FROM "كشف"')
    columns = tuple(item[0] for item in cursor.description)
    rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
    return columns, rows


# --------------------------------------------------------------- الامتدادات


@pytest.mark.parametrize(
    ("name", "text"),
    [("statement.ofx", OFX_SGML), ("statement.mt940", MT940), ("statement.camt", CAMT)],
    ids=["ofx", "mt940", "camt"],
)
def test_a_statement_suffix_is_its_own_kind(tmp_path: Path, name: str, text: str) -> None:
    """امتداد الكشف بيتعرف عليه، ومش بيروح لقارئ XML أو CSV."""
    assert detect_kind(_write(tmp_path, name, text)) == "statement"


def test_a_camt_file_named_xml_is_still_a_statement(tmp_path: Path) -> None:
    """كامت ملف XML؛ المحتوى بيقول إنه كشف، والمحتوى أقوى من الامتداد."""
    path = _write(tmp_path, "statement.xml", CAMT)
    assert detect_kind(path) == "statement"
    assert preview(_request(path)).kind == "statement"


# ------------------------------------------------------------------ المعاينة


def test_the_preview_shows_debit_and_credit_as_two_columns(tmp_path: Path) -> None:
    """عمودين منفصلين، مش عمود مبلغ بإشارة — دي طريقة المراجعين."""
    result = preview(_request(_write(tmp_path, "s.camt", CAMT)))
    assert "مدين" in result.columns
    assert "دائن" in result.columns
    assert "المبلغ" not in result.columns
    # الرصيد الافتتاحي، حركتين، الرصيد الختامي.
    assert result.row_count == 4
    opening, first, second, closing = result.rows
    assert opening[result.columns.index("البيان")] == "رصيد افتتاحي"
    assert first[result.columns.index("مدين")] is not None
    assert first[result.columns.index("دائن")] is None
    assert second[result.columns.index("دائن")] is not None
    assert second[result.columns.index("مدين")] is None
    assert closing[result.columns.index("البيان")] == "رصيد ختامي"


# ------------------------------------------------------------------ الجدول


def test_the_statement_lands_in_the_project_as_a_table(tmp_path: Path) -> None:
    """`execute` بيسجّل جدول فيه الأرقام زي ما هي، والرصيدين في عمود الرصيد."""
    columns, rows = _table_rows(_write(tmp_path, "s.camt", CAMT))
    assert columns == (
        "التاريخ",
        "تاريخ القيمة",
        "المرجع",
        "مدين",
        "دائن",
        "البيان",
        "الطرف الآخر",
        "الرصيد",
        "العملة",
    )
    assert len(rows) == 4
    assert str(rows[0]["الرصيد"]) == "5000.00"
    assert str(rows[1]["مدين"]) == "1500.00"
    assert rows[1]["دائن"] is None
    assert str(rows[2]["دائن"]) == "2500.00"
    assert rows[2]["مدين"] is None
    assert str(rows[3]["الرصيد"]) == "6000.00"


# --------------------------------------------------------------- المطابقة


@pytest.mark.parametrize(
    ("name", "text", "balance_rows"),
    # (الملف, عدد الرصيدين) — OFX في العينة بيدي رصيد ختامي بس.
    [("s.camt", CAMT, 2), ("s.ofx", OFX_SGML, 1), ("s.mt940", MT940, 2)],
    ids=["camt", "ofx", "mt940"],
)
def test_the_table_feeds_the_reconciliation(
    tmp_path: Path, name: str, text: str, balance_rows: int
) -> None:
    """الجدول اللي دخل المشروع بيتقرا بـ`fiscal.bank`: الحركات والرصيد."""
    _columns, rows = _table_rows(_write(tmp_path, name, text))
    movements, balances = parse_statement_rows(rows)
    assert len(movements) == 2
    assert len(balances) == balance_rows
    kinds = {item.kind for item in balances}
    assert "closing" in kinds
    result = reconcile(movements, [], book_balance="5000.00", balances=balances)
    assert result.closing is not None
    assert len(result.statement_only) == 2


# ----------------------------------------------------- الرفض في آخر المسار


def test_a_comma_decimal_statement_is_refused_by_the_import_screen_path(tmp_path: Path) -> None:
    """`1500,00` في كامت بيترفض عند الاستيراد نفسه، مش بيتحوّل لـ150000."""
    text = CAMT.replace(">1500.00<", ">1500,00<")
    path = _write(tmp_path, "comma.camt", text)
    with pytest.raises(Exception) as caught:  # noqa: PT011 - الكود هو اللي بيتأكد
        preview(_request(path))
    assert "OMNI-RDR-074" in str(caught.value)


def test_the_same_refusal_comes_from_execute(tmp_path: Path) -> None:
    """ونفس الرفض لو الملف عدّى المعاينة ووصل للتحميل."""
    text = CAMT.replace(">5000.00<", ">5000,00<")
    path = _write(tmp_path, "comma2.camt", text)
    with pytest.raises(Exception) as caught:  # noqa: PT011 - الكود هو اللي بيتأكد
        _table_rows(path)
    assert "OMNI-RDR-074" in str(caught.value)
