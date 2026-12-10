"""DF-08: an OCR score is not proof that digits survived the scan."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from omni.extract import ExtractOptions, extract_document
from omni.extract import engine as extraction
from omni.extract.models import BBox, Word
from omni.imports import ImportRequest, preview


def _scan_number(tmp_path: Path) -> tuple[Path, Path]:
    pdf = tmp_path / "scan.pdf"
    png = tmp_path / "scan.png"
    with pymupdf.open() as source:  # type: ignore[no-untyped-call]
        page = source.new_page()
        page.insert_text((72, 100), "Total 120.00")
        pixels = page.get_pixmap()
        pixels.save(png)
        with pymupdf.open() as scan:  # type: ignore[no-untyped-call]
            scan.new_page().insert_image(page.rect, filename=str(png))
            scan.save(pdf)
    return pdf, png


@pytest.mark.parametrize(
    ("score", "read_total", "review_reason"),
    [
        (0.30, True, "low_confidence"),
        (0.99, True, "ocr_number_unverified"),
        (0.99, False, "missing"),
    ],
)
def test_df08_report_warns_even_when_the_engine_misses_the_number(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    score: float,
    read_total: bool,
    review_reason: str,
) -> None:
    path, _png = _scan_number(tmp_path)

    def recognize(*_args: object) -> tuple[list[Word], dict[str, float]]:
        text = "Total ١٢٠.٠٠" if read_total else "Total"
        return [Word(text=text, bbox=BBox(72, 90, 134, 104), page=0, confidence=score)], {
            "mean_confidence": score,
        }

    monkeypatch.setattr(extraction, "_ocr_page", recognize)
    monkeypatch.setattr(extraction, "engine_info", lambda: {"engine": "test"})
    result = extract_document(path, ExtractOptions(isolate=False, tables=False))
    report = result.to_dict()["report"]
    assert report["ocr_pages"] == 1
    issue = next((entry for entry in report["issues"] if entry["code"] == "OMNI-EXT-104"), None)
    assert issue is not None
    assert issue["severity"] == "warning"
    assert "omitted" in issue["message_en"]
    assert issue["context"]["page"] == 0
    total = next(field for field in report["fields"] if field["field"] == "total")
    assert (total["value"] is not None) == read_total
    if read_total:
        assert total["validated"] is not True
    assert any(
        item["field"] == "total" and item["reason"] == review_reason for item in report["review"]
    )


def test_df08_mixed_pdf_preview_names_the_unread_page(tmp_path: Path) -> None:
    _pdf, png = _scan_number(tmp_path)
    mixed = tmp_path / "mixed.pdf"
    with pymupdf.open() as document:  # type: ignore[no-untyped-call]
        document.new_page().insert_text(
            (72, 100), "Digital page 1 has sufficient text and a real reference number 123456789."
        )
        page = document.new_page()
        page.insert_image(page.rect, filename=str(png))
        document.save(mixed)
    result = preview(ImportRequest(mixed, "t"))
    # The text-layer column is read by a person: an Arabic label, not True/False.
    assert result.rows[0][2] == "نعم"
    assert result.rows[1] == (2, "", "لا")
    assert not any(isinstance(row[2], bool) for row in result.rows)
    assert any(
        "صفحات بلا طبقة نص كافية: 2" in note and "فممكن أرقام ما تظهرش" in note
        for note in result.notes
    )


@pytest.mark.parametrize("text", ["Total ١٢٠.٠٠", "Total", ""])
def test_df08_image_warning_reaches_import_screen_when_digits_are_wrong_or_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    request: pytest.FixtureRequest,
) -> None:
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from omni.extract import ocr  # noqa: PLC0415 - stub only the recognizer
    from omni.readers import isolate  # noqa: PLC0415 - keep the mock on all platforms
    from omni.ui.app import create_app  # noqa: PLC0415 - optional desktop dependency
    from omni.ui.shell.import_screen import ImportScreen  # noqa: PLC0415

    _pdf, path = _scan_number(tmp_path)
    score = 0.30 if any(char.isdecimal() for char in text) else 0.99
    words = [Word(text=text, bbox=BBox(72, 90, 134, 104), page=0, confidence=score)] if text else []
    monkeypatch.setattr(ocr, "ocr_image", lambda *_args, **_kwargs: (words, {}))
    monkeypatch.setattr(ocr, "available_languages", lambda: ("ara", "eng"))
    monkeypatch.setattr(isolate, "run", isolate.call)
    app = create_app([])
    screen = ImportScreen(lambda filename: preview(ImportRequest(Path(filename), "test")).as_dict())
    request.addfinalizer(screen.close)
    screen.path_field.setText(str(path))
    screen.show()
    app.processEvents()
    screen.request_preview()
    assert "يفوّت أرقام خالص" in screen.notes.text()
    assert "راجع كل الأرقام في الصورة الأصلية" in screen.notes.text()
    assert screen.table.rowCount() == len(words)
    if words:
        status = screen.table.item(0, 2)
        assert status is not None
        assert "يحتاج تحقق" in status.text()
