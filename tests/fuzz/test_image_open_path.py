"""An image opens through the OCR engine, and says so when OCR is missing.

Measured before this guard: ``.png`` was not in the open list at all, so a screenshot
or a photographed invoice was refused with "صيغة غير مدعومة" even though the OCR path
was built and tested. Built but not wired is the same as missing to the user.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pymupdf
import pytest

from omni.core.exceptions import OmniError
from omni.extract import ocr as ocr_module
from omni.imports import SUPPORTED_KINDS, ImportRequest, detect_kind, execute, preview

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")


@pytest.fixture
def page_png(tmp_path: Path) -> Path:
    """A real page rendered to PNG, with Arabic text on it."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 120), "invoice total 410.40")
    target = tmp_path / "page.png"
    document[0].get_pixmap(dpi=200).save(str(target))
    document.close()
    return target


def test_every_image_suffix_is_in_the_open_list() -> None:
    for suffix in IMAGE_SUFFIXES:
        assert SUPPORTED_KINDS[suffix] == "image"
        assert detect_kind(f"photo{suffix}") == "image"


def test_a_png_opens_and_returns_lines(page_png: Path) -> None:
    if not ocr_module.available_languages():
        pytest.skip("Tesseract is not installed on this machine")
    result = preview(ImportRequest(page_png, "t"))
    assert result.kind == "image"
    assert result.row_count >= 1
    assert "410.40" in " ".join(str(cell) for row in result.rows for cell in row)
    assert "من OCR — يحتاج تحقق" in result.columns


def test_a_png_imports_as_a_table(page_png: Path) -> None:
    if not ocr_module.available_languages():
        pytest.skip("Tesseract is not installed on this machine")
    connection = duckdb.connect()
    assert execute(ImportRequest(page_png, "t"), connection) >= 1
    assert connection.execute("SELECT count(*) FROM t").fetchone()[0] >= 1


def test_a_png_without_ocr_is_refused_with_a_code(
    page_png: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No Tesseract is a sentence about OCR, not "unsupported format"."""
    monkeypatch.setattr(ocr_module, "available_languages", lambda: ())
    with pytest.raises(OmniError) as caught:
        preview(ImportRequest(page_png, "t"))
    assert caught.value.code == "OMNI-IO-012"
    assert "OCR غير متاح" in str(caught.value)


def test_the_refusal_message_lists_the_suffixes_it_actually_reads() -> None:
    """The list in the message is generated, so it cannot fall behind the code."""
    with pytest.raises(OmniError) as caught:
        detect_kind("thing.zip")
    message = str(caught.value)
    for suffix in SUPPORTED_KINDS:
        assert suffix in message
