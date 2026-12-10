"""بوابة الجودة على مسار الاستيراد: تطبيع وتحقّق قبل ما الملف يوصل للجدول.

الاختبار بيمشي من `preview()` نفسه — نفس الدالة اللي شاشة الاستيراد بتناديها —
عشان يثبت إن البوابة على المسار مش في ملف جنب المسار.
"""

from __future__ import annotations

from pathlib import Path

from omni.imports import ImportRequest, preview
from omni.imports.quality import check_rows


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_cell_with_diacritics_is_normalized_before_the_grid(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "names.csv",
        "الاسم,المبلغ\nأحمَد  علي,١٢٣\nسالم,٤٥\n",
    )

    result = preview(ImportRequest(path, "t"))

    notes = " ".join(result.notes)
    assert "طُبّع" in notes, notes
    assert "الاسم" in notes
    # الصفوف بتحتفظ بنص الملف كما هو: مفتاح التطبيع للربط والمقارنة، ولو كتبناه
    # مكان النص الأصلي نبقى غيّرنا بيانات المستخدم عشان اختبار يعدّي.
    assert result.rows[0][0] == "أحمَد  علي"
    quality = check_rows(result.columns, result.rows)
    # الصف اللي بيتعرض بيفضل نص الملف، والمفتاح اللي بيتكوّن للمطابقة حاجة تانية.
    assert quality.rows[0][0] == "أحمَد  علي"
    assert quality.keys[0][0] != "أحمَد  علي", "مفتاح التطبيع ما اتكوّنش"


def test_a_column_with_a_hole_is_reported_by_validation(tmp_path: Path) -> None:
    path = _write(tmp_path, "holes.csv", "الاسم,المبلغ\nسالم,\nناصر,10\n")

    result = preview(ImportRequest(path, "t"))

    assert any("التحقّق وجد" in note for note in result.notes), result.notes


def test_a_clean_file_says_it_passed_both(tmp_path: Path) -> None:
    path = _write(tmp_path, "clean.csv", "name,amount\nSalem,10\nNasser,20\n")

    result = preview(ImportRequest(path, "t"))

    assert any("لم يتغيّر شيء" in note for note in result.notes), result.notes


def test_the_quality_note_comes_after_the_reader_notes(tmp_path: Path) -> None:
    path = _write(tmp_path, "notes.csv", "الاسم,المبلغ\nأحمَد,١\n")

    result = preview(ImportRequest(path, "t"))

    assert result.notes, "المعاينة بلا ملاحظات"
    assert "طُبّع" in result.notes[-1] or "التحقّق" in result.notes[-1]
