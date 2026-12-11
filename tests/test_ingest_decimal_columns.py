"""عمود مبالغ في مصنف إكسل: الكسور بتفضل، والعمود ما بيتقصّش بصمت.

العينة اللي بيستنتج منها المحرك النوع بتقرا أول ٢٠٠ خلية. عمود أول ٢٣٠ قيمة فيه
صحيحة وآخر ١٠ فيها كسور كان بيتقرا صحيح، وكل قيمة بتتحول `int()` فبقت 1000.50
مساوية 1000 من غير أي رسالة. الاختبار ده بيقيس المبلغ اللي كان بيضيع.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from omni.ingest.engine import IngestOptions, ingest
from omni.ingest.models import ColumnKind


def _workbook(directory: Path, amounts: list[object]) -> Path:
    book = Workbook()
    sheet = book.active
    sheet.title = "الأستاذ"
    sheet.append(["الحساب", "المبلغ"])
    for index, amount in enumerate(amounts):
        sheet.append([f"A{index:04d}", amount])
    path = directory / "decimals.xlsx"
    book.save(path)
    return path


def test_a_decimal_after_the_sample_is_kept_not_cut(tmp_path: Path) -> None:
    """٢٤٠ صف: ٢٣٠ صحيح و١٠ فيهم 1000.50 — المجموع 240,005 مش 240,000."""
    amounts: list[object] = [1000] * 230 + [1000.50] * 10
    result = ingest(_workbook(tmp_path, amounts), options=IngestOptions())
    table = result.tables[0]

    column = table.table.column("المبلغ")
    values = column.to_pylist()
    assert sum(value for value in values if value is not None) == Decimal("240005")
    assert values[-1] == Decimal("1000.50")
    profile = next(item for item in table.profiles if item.name == "المبلغ")
    assert profile.kind is ColumnKind.DECIMAL
    # الرسالة بتقول اللي حصل: العمود اتقري صحيح في الأول وفيه كسور بعد كده.
    assert profile.widened_from == ColumnKind.INTEGER.value
    codes = [issue["code"] for issue in result.report.issues]
    assert "OMNI-ING-108" in codes


def test_an_integer_column_stays_an_integer(tmp_path: Path) -> None:
    """العمود اللي كله صحيح بيفضل صحيح: مفيش تحويل عشري من غير سبب."""
    result = ingest(_workbook(tmp_path, [1000] * 12), options=IngestOptions())
    profile = next(item for item in result.tables[0].profiles if item.name == "المبلغ")

    assert profile.kind is ColumnKind.INTEGER
    assert profile.widened_from == ""
    assert "OMNI-ING-108" not in [issue["code"] for issue in result.report.issues]


def test_the_caller_can_name_a_column_that_must_stay_decimal(tmp_path: Path) -> None:
    """`decimal_columns` بيثبّت النوع قبل القراءة: عينة صحيحة مش بتغيّر قرار المحاسب."""
    result = ingest(
        _workbook(tmp_path, [1000] * 12),
        options=IngestOptions(decimal_columns=("المبلغ",)),
    )
    table = result.tables[0]
    profile = next(item for item in table.profiles if item.name == "المبلغ")

    assert profile.kind is ColumnKind.DECIMAL
    assert table.table.column("المبلغ").to_pylist()[0] == Decimal("1000")


def test_the_streaming_reader_refuses_rather_than_cuts(tmp_path: Path) -> None:
    """القراءة المتدفقة بتكتب السكيما مرة واحدة: تقص الكسر ممنوع، فالرفض هو الجواب."""
    from omni.ingest.streaming import StreamError, stream_text_to_arrow
    from omni.storage.budget import MemoryBudget

    path = tmp_path / "amounts.csv"
    lines = ["item,amount"] + [f"p{index},1000" for index in range(240)]
    lines += [f"d{index},1000.50" for index in range(5)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(StreamError) as caught:
        stream_text_to_arrow(
            path,
            tmp_path / "amounts.arrow",
            budget=MemoryBudget(limit_bytes=512 * 1024 * 1024),
            sample_rows=200,
            batch_rows=50,
        )
    assert caught.value.code == "OMNI-ING-053"
    assert "amount" in str(caught.value.context)
