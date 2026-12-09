"""Reading order, columns, headers and footers.

A page is not a stream: it is a set of lines placed on a canvas, sometimes in two
columns, sometimes with a header that repeats on every page. This module turns
placed words into the order a person would read them, and separates the furniture
(repeated headers and footers) from the content.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from omni.extract.models import BBox, Block, PageLayout, TextLine, Word
from omni.extract.normalize import normalize_text

LINE_TOLERANCE = 2.5
COLUMN_GAP_RATIO = 0.08


def group_lines(words: Iterable[Word]) -> list[TextLine]:
    """Group words into lines by vertical overlap, then order each line."""
    buckets: list[list[Word]] = []
    for word in sorted(words, key=lambda item: (item.bbox.y0, item.bbox.x0)):
        centre = (word.bbox.y0 + word.bbox.y1) / 2
        placed = False
        for bucket in buckets:
            reference = sum((item.bbox.y0 + item.bbox.y1) / 2 for item in bucket) / len(bucket)
            if abs(reference - centre) <= max(LINE_TOLERANCE, word.bbox.height * 0.4):
                bucket.append(word)
                placed = True
                break
        if not placed:
            buckets.append([word])
    lines = [TextLine.from_words(bucket, bucket[0].page) for bucket in buckets if bucket]
    return sorted(lines, key=lambda line: (round(line.bbox.y0, 1), line.bbox.x0))


def lines_from_blocks(blocks: Iterable[Block]) -> list[TextLine]:
    """Lines as the PDF itself groups them.

    Arabic drawn through a shaping engine can be split into per-glyph fragments
    when the page is read word by word; the block/span view keeps the words
    whole, so digital pages take their lines from here.
    """
    lines: list[TextLine] = []
    for block in blocks:
        if block.kind != "text":
            continue
        lines.extend(block.lines)
    return sorted(lines, key=lambda line: (round(line.bbox.y0, 1), line.bbox.x0))


def column_bands(lines: list[TextLine], page_width: float) -> list[tuple[float, float]]:
    """Vertical bands separated by a gap wide enough to be a column gutter."""
    if not lines:
        return []
    spans = sorted((line.bbox.x0, line.bbox.x1) for line in lines)
    bands: list[list[float]] = [[spans[0][0], spans[0][1]]]
    minimum_gap = page_width * COLUMN_GAP_RATIO
    for left, right in spans[1:]:
        if left - bands[-1][1] > minimum_gap:
            bands.append([left, right])
        else:
            bands[-1][1] = max(bands[-1][1], right)
    return [(left, right) for left, right in bands]


def reading_order(lines: list[TextLine], page_width: float) -> list[TextLine]:
    """Order lines column by column, top to bottom inside each column."""
    bands = column_bands(lines, page_width)
    if len(bands) <= 1:
        return sorted(lines, key=lambda line: (round(line.bbox.y0, 1), line.bbox.x0))

    def band_of(line: TextLine) -> int:
        centre = line.bbox.center[0]
        for index, (left, right) in enumerate(bands):
            if left - 1 <= centre <= right + 1:
                return index
        return len(bands) - 1

    return sorted(lines, key=lambda line: (band_of(line), round(line.bbox.y0, 1), line.bbox.x0))


def page_text(lines: list[TextLine]) -> str:
    """Join lines with newlines, keeping their order."""
    return "\n".join(line.text for line in lines)


def repeated_texts(pages: list[PageLayout], *, minimum_ratio: float = 0.6) -> set[str]:
    """Lines that appear on most pages, i.e. running headers and footers."""
    if len(pages) < 2:
        return set()
    counter: Counter[str] = Counter()
    for page in pages:
        seen = {normalize_text(line.text) for line in group_lines(page.words)}
        counter.update(seen)
    threshold = max(2, int(len(pages) * minimum_ratio))
    return {text for text, count in counter.items() if count >= threshold and text}


def split_furniture(
    page: PageLayout, repeated: set[str], *, band_ratio: float = 0.12
) -> tuple[list[TextLine], list[TextLine]]:
    """Split a page's lines into (content, furniture).

    A line counts as furniture when it repeats across pages *and* sits in the top
    or bottom band of the page; a repeated sentence in the middle of the page is
    content that happens to repeat.
    """
    lines = reading_order(group_lines(page.words), page.width)
    top = page.height * band_ratio
    bottom = page.height * (1 - band_ratio)
    content: list[TextLine] = []
    furniture: list[TextLine] = []
    for line in lines:
        in_band = line.bbox.y1 <= top or line.bbox.y0 >= bottom
        if in_band and normalize_text(line.text) in repeated:
            furniture.append(line)
        else:
            content.append(line)
    return content, furniture


def nearest_line(
    lines: list[TextLine], bbox: BBox, *, direction: str = "right", max_distance: float = 260.0
) -> TextLine | None:
    """The closest line on one side of a box, on the same baseline band.

    ``direction`` is ``"right"`` or ``"left"``; for Arabic documents the value of
    a label is usually to its left, for English to its right.
    """
    centre_y = bbox.center[1]
    best: tuple[float, TextLine] | None = None
    for line in lines:
        if abs(line.bbox.center[1] - centre_y) > max(line.bbox.height, bbox.height) * 0.8:
            continue
        if direction == "right" and line.bbox.x0 < bbox.x1 - 1:
            continue
        if direction == "left" and line.bbox.x1 > bbox.x0 + 1:
            continue
        distance = line.bbox.x0 - bbox.x1 if direction == "right" else bbox.x0 - line.bbox.x1
        if distance > max_distance:
            continue
        if best is None or distance < best[0]:
            best = (distance, line)
    return best[1] if best else None
