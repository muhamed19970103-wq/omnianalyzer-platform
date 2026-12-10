"""Unit tests for the layout, table and worker modules on their own."""

from __future__ import annotations

import pymupdf
import pytest

from omni.extract import ExtractOptions, extract_document
from omni.extract.engine import reading_order_for_page
from omni.extract.layout import (
    column_bands,
    group_lines,
    nearest_line,
    reading_order,
    reads_right_to_left,
    repeated_texts,
    split_furniture,
)
from omni.extract.models import BBox, Block, PageLayout, TableGrid, TextLine, Word
from omni.extract.ocr import OcrError, available_languages, ocr_image, paddle_available
from omni.extract.tables import (
    detect_page_tables,
    mark_nested,
    stitch_multipage,
    tables_from_words,
)
from omni.extract.workers import WorkerPool


def _word(text: str, x0: float, y0: float, x1: float | None = None, page: int = 0) -> Word:
    return Word(
        text=text,
        bbox=BBox(x0, y0, x1 if x1 is not None else x0 + 40, y0 + 10),
        page=page,
        confidence=0.9,
    )


def _page(number: int, lines: list[str], *, method: str = "text") -> PageLayout:
    words: list[Word] = []
    for index, text in enumerate(lines):
        words.append(_word(text, 50, 60 + index * 20))
    text_lines = group_lines(words)
    blocks = tuple(
        Block(kind="text", bbox=line.bbox, page=number, text=line.text, lines=(line,))
        for line in text_lines
    )
    return PageLayout(
        number=number,
        width=595.0,
        height=842.0,
        rotation=0,
        words=tuple(words),
        blocks=blocks,
        has_text=True,
        image_count=0,
        method=method,
    )


class TestLayout:
    """Column detection, reading order and running headers."""

    def test_column_bands_find_two_columns(self) -> None:
        """Lines on the left and right of the page give two bands."""
        lines = group_lines([_word("left", 40, 100), _word("right", 400, 220)])
        bands = column_bands(lines, 595.0)
        assert len(bands) == 2
        assert bands[0][0] < bands[1][0]

    def test_reading_order_returns_every_line(self) -> None:
        """Reading order never drops a line."""
        lines = group_lines([_word("a", 40, 100), _word("b", 400, 100), _word("c", 40, 300)])
        ordered = reading_order(lines, 595.0)
        assert len(ordered) == len(lines)

    def test_repeated_texts_finds_a_running_header(self) -> None:
        """Text on every page is furniture, not content."""
        pages = [
            _page(0, ["ACME BANK", "opening 5000.00"]),
            _page(1, ["ACME BANK", "closing 8029.50"]),
        ]
        repeated = repeated_texts(pages)
        assert any("acme" in text.lower() for text in repeated)

    def test_split_furniture_separates_the_header(self) -> None:
        """The header line lands in furniture and the rest stays content."""
        page = _page(0, ["ACME BANK", "opening 5000.00"])
        content, furniture = split_furniture(page, {"acme bank"})
        assert all("acme" not in line.text.lower() for line in content)
        assert any("acme" in line.text.lower() for line in furniture)

    def test_nearest_line_finds_the_value_to_the_right(self) -> None:
        """A label's value is the closest line on the requested side."""
        label = TextLine(text="Total:", bbox=BBox(40, 100, 90, 110), page=0)
        value = TextLine(text="410.40", bbox=BBox(120, 101, 180, 111), page=0)
        found = nearest_line([label, value], label.bbox, direction="right")
        assert found is not None
        assert "410.40" in found.text


class TestTables:
    """Grids built from words, stitched across pages, and nesting."""

    def test_tables_from_words_builds_a_grid(self) -> None:
        """Aligned words in three rows and three columns become a grid."""
        words = [
            _word(text, x, y)
            for y in (100, 130, 160)
            for text, x in (("Item", 50), ("Qty", 200), ("200.00", 350))
        ]
        tables = tables_from_words(words, 0)
        assert tables
        assert len(tables[0].cells) >= 2
        assert tables[0].ruled is False

    def test_stitch_multipage_merges_matching_headers(self) -> None:
        """Two pages of the same table become one grid with both bodies."""
        first = TableGrid(
            page=0,
            bbox=BBox(0, 0, 500, 200),
            cells=[["Item", "Amount"], ["Paper", "200.00"]],
            strategy="words",
            ruled=False,
            header=["Item", "Amount"],
            confidence=0.8,
            pages=(0,),
        )
        second = TableGrid(
            page=1,
            bbox=BBox(0, 0, 500, 200),
            cells=[["Item", "Amount"], ["Toner", "120.00"]],
            strategy="words",
            ruled=False,
            header=["Item", "Amount"],
            confidence=0.8,
            pages=(1,),
        )
        stitched = stitch_multipage([first, second])
        assert len(stitched) == 1
        assert len(stitched[0].cells) == 3
        assert stitched[0].pages == (0, 1)

    def test_mark_nested_records_an_inner_table(self) -> None:
        """A table inside another table's box is recorded as nested."""
        outer = TableGrid(
            page=0,
            bbox=BBox(0, 0, 500, 400),
            cells=[["a", "b"], ["c", "d"]],
            strategy="words",
            ruled=True,
            confidence=0.9,
        )
        inner = TableGrid(
            page=0,
            bbox=BBox(50, 50, 200, 150),
            cells=[["x", "y"], ["z", "w"]],
            strategy="words",
            ruled=True,
            confidence=0.9,
        )
        marked = mark_nested([outer, inner])
        assert marked[0].nested
        assert marked[0].nested[0].bbox.x0 == 50

    def test_detect_page_tables_on_a_drawn_grid(self) -> None:
        """A drawn grid is either detected or reported, never crashes."""
        document = pymupdf.open()
        page = document.new_page()
        for x in (60, 200, 340):
            page.draw_line((x, 100), (x, 200))
        for y in (100, 140, 180, 200):
            page.draw_line((60, y), (340, y))
        page.insert_text((70, 130), "Item", fontsize=10)
        page.insert_text((210, 130), "Amount", fontsize=10)
        tables = detect_page_tables(page, 0)
        document.close()
        assert isinstance(tables, list)


class TestWorkerPool:
    """The pool keeps a record of every outcome."""

    def test_pool_counts_crashes(self) -> None:
        """One healthy task and one killed task give a crash count of one."""
        pool = WorkerPool(timeout=30)
        assert pool.run("echo", {"value": 1}).ok
        assert not pool.run("crash_on_purpose", {"signal": 9}).ok
        summary = pool.summary()
        assert pool.crashes == 1
        assert summary["failures"] == 1
        assert summary["tasks"] == 2


class TestOcrErrors:
    """The recogniser fails with a typed error, never a traceback."""

    def test_garbage_image_is_a_typed_error(self) -> None:
        """Bytes that are not an image are reported with a code."""
        with pytest.raises(OcrError) as caught:
            ocr_image(b"not an image at all", page=0)
        assert caught.value.code.startswith("OMNI-EXT")

    def test_paddle_availability_is_a_boolean(self) -> None:
        """The paddle probe answers a boolean without raising."""
        assert isinstance(paddle_available(), bool)


class TestOcrEnvironment:
    """The engine reports where its language data came from."""

    def test_tessdata_dir_honours_the_environment(self, tmp_path, monkeypatch) -> None:
        """OMNI_TESSDATA wins over the home directory default."""
        from omni.extract import ocr

        monkeypatch.setenv("OMNI_TESSDATA", str(tmp_path))
        assert ocr.tessdata_dir() == tmp_path

    def test_available_languages_is_a_sequence(self) -> None:
        """The language probe answers a list of names, never None."""
        languages = available_languages()
        assert isinstance(languages, (list, tuple))
        assert all(" " not in name for name in languages)


class TestReviewReasons:
    """A value that failed its arithmetic is queued with that reason."""

    def test_failed_validation_is_queued(self) -> None:
        """validated=False sends the value to the human queue."""
        from omni.extract.models import ExtractedValue
        from omni.extract.review import build_review_queue

        value = ExtractedValue(
            field="total", value="410.40", confidence=0.95, method="text", validated=False
        )
        items = build_review_queue([value], threshold=0.9)
        assert items
        assert "arith" in items[0].reason.lower()


def test_two_columns_sharing_a_baseline_read_column_by_column() -> None:
    """A two-column page reads down the left column before the right one."""
    document = pymupdf.open()
    page = document.new_page()
    for index, y in enumerate((100.0, 130.0, 160.0)):
        page.insert_text((60, y), f"L{index + 1}", fontsize=12)
        page.insert_text((330, y), f"R{index + 1}", fontsize=12)
    words = [
        Word(text=item[4], bbox=BBox(item[0], item[1], item[2], item[3]), page=1, confidence=1.0)
        for item in page.get_text("words")
    ]
    ordered = reading_order(group_lines(words, page.rect.width), page.rect.width)
    assert [line.text for line in ordered] == ["L1", "L2", "L3", "R1", "R2", "R3"]


def test_an_arabic_page_reads_its_right_hand_column_first() -> None:
    """Arabic runs right to left, so the right column is read first."""
    words = []
    for index in range(3):
        y = 100.0 + index * 30
        words.append(Word(text="\u064a" + str(index), bbox=BBox(60, y, 70, y + 10), page=1))
        words.append(Word(text="\u0627" + str(index), bbox=BBox(330, y, 340, y + 10), page=1))
    lines = group_lines(words, 595.0)
    ordered = reading_order(lines, 595.0, rtl=reads_right_to_left(lines))
    assert reads_right_to_left(lines) is True
    assert [line.bbox.x0 for line in ordered[:3]] == [330, 330, 330]


def test_a_two_column_pdf_reads_column_by_column_through_extraction(tmp_path) -> None:
    """The extraction path itself orders a two-column page column by column."""
    document = pymupdf.open()
    page = document.new_page()
    for index, y in enumerate((100.0, 130.0, 160.0)):
        page.insert_text((60, y), f"LEFT{index + 1} the left column carries this line", fontsize=11)
        page.insert_text(
            (330, y), f"RIGHT{index + 1} the right column carries this line", fontsize=11
        )
    path = tmp_path / "two-column.pdf"
    document.save(path)
    result = extract_document(path, ExtractOptions(ocr=False))
    lines = reading_order_for_page(result.pages[0])
    assert [line.text.split()[0] for line in lines] == [
        "LEFT1",
        "LEFT2",
        "LEFT3",
        "RIGHT1",
        "RIGHT2",
        "RIGHT3",
    ]
