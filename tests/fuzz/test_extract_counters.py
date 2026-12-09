"""The extraction report's page counters, against pages whose kind is known.

``digital_pages`` and ``scanned_pages`` are what a screen reads to warn "this file
is pictures, not text". A counter that answers zero for a page that is plainly a
scan is worse than an exception: nothing fails, nothing is logged, and the warning
never appears.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from omni.extract.engine import ExtractOptions, extract_document


def _scanned_pdf(path: Path) -> Path:
    """One page that carries an image and no text layer at all."""
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300), 0)
    pixmap.set_rect(pixmap.irect, (180, 30, 30))
    page.insert_image(pymupdf.Rect(60, 60, 460, 360), pixmap=pixmap)
    document.save(path)
    document.close()
    return path


def _text_pdf(path: Path) -> Path:
    """One page with a real text layer, long enough to clear MIN_TEXT_CHARS."""
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text(
        (50, 80),
        "INVOICE 2026-0042 issued to Acme Trading LLC, total 1250.00 EGP, due 2026-01-15.",
    )
    document.save(path)
    document.close()
    return path


def test_a_scanned_page_is_counted_as_scanned(tmp_path: Path) -> None:
    """One image-only page: pages=1 and scanned_pages=1, not zero."""
    result = extract_document(_scanned_pdf(tmp_path / "scan.pdf"), ExtractOptions())
    report = result.report
    assert report.pages == 1
    assert report.digital_pages == 0
    assert report.scanned_pages == 1, (
        f"a page with no text layer counted as scanned_pages={report.scanned_pages}"
    )
    assert not result.pages[0].has_text


def test_a_text_page_is_counted_as_digital(tmp_path: Path) -> None:
    """One page with text: digital_pages=1 and scanned_pages=0."""
    result = extract_document(_text_pdf(tmp_path / "text.pdf"), ExtractOptions())
    report = result.report
    assert report.pages == 1
    assert report.digital_pages == 1
    assert report.scanned_pages == 0
    assert result.pages[0].has_text


@pytest.mark.parametrize("builder", [_scanned_pdf, _text_pdf])
def test_every_page_is_counted_exactly_once(tmp_path: Path, builder: object) -> None:
    """Digital plus scanned pages add up to the pages that were read."""
    path = builder(tmp_path / "one.pdf")  # type: ignore[operator]
    report = extract_document(path, ExtractOptions()).report
    assert report.digital_pages + report.scanned_pages == report.pages
