"""ملف CSV زي اللي بيطلع من شيت محاسبة: القيمة اللي فيها فاصلة آلاف.

العيوب اللي الاختبار ده بيحرسها، كلها مقاسة على نفس الملف:
- `1,234.50` غير مقتبسة بتقسم الصف لخليتين، والصف كان بيتعرض ويُفحص كأنه ناقص
  خلية بلا أي ملاحظة — يعني المبلغ يقرا 1 بدل 1234.50.
- `_coerce` كان بيعمل `int()` ثم `float()`، فـ`12.5` تبقى float ثنائي في عمود
  فلوس، و«1,234.50» و«1.000,25» و«(120.00)» تفضل نص.
- بوابة الجودة كانت بتطبّع كل خلية كنص، فالنسبة والمبلغ ما كانوش بيعدّوا على
  قارئ الأرقام أصلًا.
- التطبيع كان بيستبدل نص العرض بمفتاح المطابقة: «أرباح» تظهر «ارباح».
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from omni.imports import ImportPreview, ImportRequest, preview
from omni.imports.quality import check_rows

LEDGER = (
    "date,desc,amount\n"
    '2026-01-05,بيع,"1,234.50"\n'
    "2026-01-06,شراء,1,234.50\n"
    "2026-01-07,أرباح,100\n"
    "2026-01-08,تسوية,12.5%\n"
)


def _preview(tmp_path: Path) -> ImportPreview:
    path = tmp_path / "ledger.csv"
    path.write_text(LEDGER, encoding="utf-8")
    return preview(ImportRequest(path, "t"), limit=10)


def test_a_split_amount_keeps_every_cell_and_is_named(tmp_path: Path) -> None:
    """الصف اللي فيه خلية زيادة يظهر بكل خلاياه، والملاحظة بتسمّي الصف."""
    shown = _preview(tmp_path)
    split = shown.rows[1]

    assert len(split) == 4
    assert split[2] == Decimal("1")
    assert split[3] == Decimal("234.50")
    assert any("الصف 2" in note and "الهيدر 3" in note for note in shown.notes)


def test_the_quality_gate_says_the_row_is_ragged(tmp_path: Path) -> None:
    """وبوابة الجودة بتقول إن الصف فيه خلايا أكتر من الأعمدة، مش تسكت."""
    shown = _preview(tmp_path)
    quality = check_rows(shown.columns, shown.rows)

    assert quality.ragged_rows == (2,)
    assert any("الصفوف 2" in note for note in quality.notes_ar())
    # الخلية الرابعة موجودة في الصف اللي بيتعرض، ما اتشالتش.
    assert len(quality.rows[1]) == 4


def test_the_preview_reads_amounts_exactly(tmp_path: Path) -> None:
    """المبالغ بتتقرا Decimal بكل أشكالها، مش نص ولا float."""
    shown = _preview(tmp_path)
    quoted = shown.rows[0][2]

    assert quoted == Decimal("1234.50")
    assert isinstance(quoted, Decimal)
    assert shown.rows[2][2] == Decimal("100")


def test_the_preview_shows_the_file_text_not_the_match_key(tmp_path: Path) -> None:
    """«أرباح» تفضل «أرباح» و«تسوية» تفضل «تسوية» في اللي المستخدم بيشوفه."""
    shown = _preview(tmp_path)
    quality = check_rows(shown.columns, shown.rows)

    assert shown.rows[2][1] == "أرباح"
    assert shown.rows[3][1] == "تسوية"
    assert quality.rows[2][1] == "أرباح"
    assert quality.rows[3][1] == "تسوية"


def test_a_percent_cell_is_read_as_a_number_by_the_gate(tmp_path: Path) -> None:
    """«12.5%» بتوصل لقارئ الأرقام، والنسبة نفسها بتتحسب."""
    shown = _preview(tmp_path)
    quality = check_rows(shown.columns, shown.rows)

    assert "amount" in quality.normalized_columns
    assert quality.rows[3][2] == "12.5%"
