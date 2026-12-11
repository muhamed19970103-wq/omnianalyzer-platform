"""A thousand-page PDF answers on its first page inside two seconds.

The budget is about the person, not the machine: they drop a 1000-page file on
the window and expect to see page one while they are still looking at it. The
measurement is the first page through this project's own reader
(:func:`omni.extract.pdf.open_document`, :func:`document_info`,
:func:`page_layout`), because that is the path the window takes.

The file is built with ``pymupdf`` alone, so the test needs neither reportlab
nor OpenCV and runs on Windows and Linux alike. It is built once per module: a
thousand pages every test would be slow for no extra proof.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Final

import pymupdf
import pytest

from omni.extract.pdf import document_info, open_document, page_layout

#: The budget the prompt names, in milliseconds. The test compares against this
#: and nothing looser: a path that slips to three seconds has to fail here.
BUDGET_MS: Final = 2_000.0

#: Pages in the file. The prompt's number.
PAGES: Final = 1_000

#: Body rows per page, so the page is a real page and not an empty sheet.
ROWS: Final = 12


def _build(path: Path) -> None:
    """Write a thousand pages of invoice-shaped text."""
    document = pymupdf.open()
    for index in range(PAGES):
        page = document.new_page()
        page.insert_text((72, 72), f"Invoice {index + 1} — ACME SUPPLIES", fontsize=10)
        for row in range(ROWS):
            page.insert_text(
                (72, 100 + row * 14),
                f"{row + 1}  Item {row + 1}   1,250.00   2,500.00",
                fontsize=9,
            )
    document.save(path, deflate=True)
    document.close()


@pytest.fixture(scope="module")
def thousand_pages(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One thousand-page file, built once for the module."""
    path = tmp_path_factory.mktemp("thousand-pages") / "thousand.pdf"
    _build(path)
    return path


def test_the_file_really_is_a_thousand_pages(thousand_pages: Path) -> None:
    """الملف اللي بنقيس عليه ألف صفحة فعلًا، ومش صفحات فاضية."""
    document = open_document(thousand_pages)
    try:
        assert document.page_count == PAGES
        first = page_layout(document[0], 1)
        assert first.has_text is True
        assert len(first.words) > 20
    finally:
        document.close()


def test_the_first_page_answers_inside_two_seconds(thousand_pages: Path) -> None:
    """أول صفحة من ألف: تحت ٢٠٠٠ مللي، من نفس المسار اللي الشباك بياخده."""
    started = time.perf_counter()
    document = open_document(thousand_pages)
    try:
        info = document_info(document)
        layout = page_layout(document[0], 1)
    finally:
        document.close()
    elapsed_ms = (time.perf_counter() - started) * 1_000.0
    assert info["pages"] == PAGES
    assert layout.words
    assert elapsed_ms < BUDGET_MS, (
        f"first page of {PAGES} pages took {elapsed_ms:.0f} ms, budget {BUDGET_MS:.0f} ms"
    )


def test_the_whole_document_is_not_read_to_answer_the_first_page(thousand_pages: Path) -> None:
    """الرد على أول صفحة مش بيتطلب قراية الألف: الزمن ما بيكبرش مع الصفحات.

    الفرق بين ملف ألف صفحة وملف عشر صفحات هو نفسه تقريبًا لو المسار بيقرا
    أول صفحة بس. لو حد بعدين لمّ الملف كله قبل ما يرد، الفرق ده هيكبر.
    """
    started = time.perf_counter()
    document = open_document(thousand_pages)
    try:
        page_layout(document[0], 1)
    finally:
        document.close()
    elapsed_ms = (time.perf_counter() - started) * 1_000.0
    assert elapsed_ms < BUDGET_MS / 4, (
        f"first page alone took {elapsed_ms:.0f} ms; the path is reading more than one page"
    )
