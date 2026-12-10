"""A page too big to render must be refused, not attempted.

The OCR path renders a page to a bitmap before a recogniser sees it. On a small
box that render is what dies: DF-08 recorded PaddleOCR at 300 dpi killed with
exit 137 on a ~2 GiB host, and a killed process tells the user nothing. The
guard turns that into an error with a code, the numbers, and what to change.
"""

from __future__ import annotations

import pymupdf
import pytest

from omni.extract.engine import MAX_PAGE_PIXELS, ExtractOptions, extract_document
from omni.extract.ocr import available_languages


def _page_of_inches(path, width_in: float, height_in: float) -> None:
    """Write a one-page PDF whose page box is ``width_in`` x ``height_in``."""
    document = pymupdf.open()
    page = document.new_page(width=width_in * 72, height=height_in * 72)
    # No text layer: a page with text is read as text and never rendered, and the
    # guard belongs to the render.
    page.draw_rect(pymupdf.Rect(10, 10, 200, 200), color=(0, 0, 0), width=1)
    document.save(path)
    document.close()


def test_a_page_too_large_for_its_dpi_is_reported_not_rendered(tmp_path) -> None:
    """54 megapixels at 300 dpi is over the limit: an error with a code, not a kill."""
    path = tmp_path / "huge.pdf"
    _page_of_inches(path, 20, 30)  # 6000 x 9000 pixels at 300 dpi
    result = extract_document(path, ExtractOptions(ocr=True, dpi=300, isolate=False, lang="eng"))
    reported = [item for item in result.report.issues if item["code"] == "OMNI-PARSE-002"]
    assert len(reported) == 1, result.report.issues
    item = reported[0]
    assert item["severity"] == "error"
    assert item["context"]["pixels"] > MAX_PAGE_PIXELS
    assert item["context"]["limit"] == MAX_PAGE_PIXELS
    assert item["context"]["dpi"] == 300
    assert "الصفحة" in item["message_ar"]
    assert "dpi" in item["message_en"]
    # The page was not read, and it says so instead of returning an empty page.
    assert result.report.ocr_pages == 0


@pytest.mark.skipif(
    "eng" not in available_languages(),
    reason="no Tesseract English data on this machine, so the page cannot be read at all",
)
def test_a_page_inside_the_limit_is_not_refused(tmp_path) -> None:
    """The guard must not touch an ordinary page: A4 at 300 dpi is 8.7 MP.

    This one reads the page, so it needs a recogniser; the refusal test above it
    does not, and still runs where no engine is installed.
    """
    path = tmp_path / "a4.pdf"
    _page_of_inches(path, 8.27, 11.69)
    result = extract_document(path, ExtractOptions(ocr=True, dpi=300, isolate=False, lang="eng"))
    assert result.report.pages == 1
