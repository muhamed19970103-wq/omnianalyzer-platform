"""The marks reach the extraction result, and a clean file keeps the old shape.

Two things are asserted here that a unit test on the detector cannot: that the
marks survive the trip into ``DocumentReport``, and that a document with no
marks produces exactly the report dictionary it produced before this feature
existed — no empty list, no new key.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from omni.extract.engine import ExtractOptions, extract_document

OPTIONS = ExtractOptions(ocr=False, tables=False, isolate=False)


def _stamped(path: Path) -> Path:
    """A page with an invoice line and a small red stamp at the bottom."""
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pixmap.set_rect(pixmap.irect, (200, 30, 30))
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 120), "Invoice 1  total 1,240.00 EGP", fontsize=11)
    page.insert_image(pymupdf.Rect(60, 700, 180, 820), stream=pixmap.tobytes("png"))
    document.save(str(path))
    document.close()
    return path


def _clean(path: Path) -> Path:
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 120), "Invoice 1  total 1,240.00 EGP", fontsize=11)
    document.save(str(path))
    document.close()
    return path


def test_a_stamped_document_reports_the_mark(tmp_path: Path) -> None:
    report = extract_document(_stamped(tmp_path / "stamped.pdf"), OPTIONS).report.to_dict()
    marks = report["signature_marks"]
    assert [mark["kind"] for mark in marks] == ["stamp-image"]
    assert marks[0]["page"] == 1
    assert marks[0]["method"].startswith("image:")
    assert set(marks[0]["bbox"]) == {"x0", "y0", "x1", "y1"}


def test_a_clean_document_carries_no_mark_key_at_all(tmp_path: Path) -> None:
    """Not an empty list: the key is absent, so old readers see the old shape."""
    report = extract_document(_clean(tmp_path / "clean.pdf"), OPTIONS).report.to_dict()
    assert "signature_marks" not in report


def test_the_rest_of_the_report_is_untouched(tmp_path: Path) -> None:
    """The keys a reader already relies on are all still there, and unchanged."""
    before = extract_document(_clean(tmp_path / "clean.pdf"), OPTIONS).report.to_dict()
    after = extract_document(_stamped(tmp_path / "stamped.pdf"), OPTIONS).report.to_dict()
    assert set(before) <= set(after)
    assert set(after) - set(before) == {"signature_marks"}
    assert before["pages"] == after["pages"] == 1
    assert before["kind"] == after["kind"]


def test_the_marks_are_read_before_the_document_closes(tmp_path: Path) -> None:
    """A closed document would raise; the call is inside the open block."""
    result = extract_document(_stamped(tmp_path / "stamped.pdf"), OPTIONS)
    assert result.report.signature_marks, "the marks were read while the file was open"
    assert all(mark.page >= 1 for mark in result.report.signature_marks)


def test_the_package_exports_the_surface(tmp_path: Path) -> None:
    from omni.extract import SignatureMark, digitally_signed, find_marks

    assert callable(find_marks)
    assert callable(digitally_signed)
    assert SignatureMark.__name__ == "SignatureMark"
    with pymupdf.open(str(_stamped(tmp_path / "stamped.pdf"))) as document:
        assert [mark.kind for mark in find_marks(document)] == ["stamp-image"]


def test_a_mark_serialises_with_its_evidence() -> None:
    from omni.extract import SignatureMark
    from omni.extract.models import BBox

    mark = SignatureMark(
        kind="text-marker", page=2, bbox=BBox(1, 2, 3, 4), method="text:mark-word", detail="ختم"
    )
    assert mark.to_dict() == {
        "kind": "text-marker",
        "page": 2,
        "bbox": {"x0": 1.0, "y0": 2.0, "x1": 3.0, "y1": 4.0},
        "method": "text:mark-word",
        "detail": "ختم",
    }
