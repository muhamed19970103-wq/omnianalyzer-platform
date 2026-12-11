"""What each printed number did: read, demoted to a candidate, lost, or misread.

Every number the page printed is followed from the text layer to the reader's
own glyphs, so the four outcomes are counted separately instead of collapsed
into one recall figure:

* ``read``      - every digit cleared the read bar, and the digits are right;
* ``candidate`` - the digits are right, but one of them is below the bar;
* ``lost``      - fewer digits were found on the page than the number has;
* ``misread``   - the digits were all found and at least one is the wrong digit.

A number that is lost or misread is a segmentation or classification failure. A
number that is only demoted is a confidence failure, which is a different fix.

    python scripts/measure_tiers.py docs/sources/eg-income-tax-law-151-2026-ar.pdf 4 7
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure_numeric_reader import number_tokens

from omni.extract import numerals

SCALE = 300 / 72.0


def printed_characters(page: pymupdf.Page) -> list[tuple[float, float, str]]:
    """Every printed character on the page, as its middle point and its text."""
    found = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for char in span["chars"]:
                    x0, y0, x1, y1 = (value * SCALE for value in char["bbox"])
                    found.append(((x0 + x1) / 2, (y0 + y1) / 2, char["c"]))
    return found


def glyphs(page: pymupdf.Page) -> list[tuple[int, int, int, int, str, float]]:
    """Every glyph the reader classified as a digit, before the bar is applied."""
    model = numerals.load_model()
    pixmap = page.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    found = []
    for box in numerals._components(numerals._binarise(gray)):
        for left, top, right, bottom in numerals._split_touching(gray, box):
            canvas = numerals.normalise(gray[top:bottom, left:right])
            if canvas is None:
                continue
            glyph, probability = numerals.classify(canvas, model)
            if glyph not in numerals.ARABIC_INDIC and glyph not in numerals.EXTENDED_INDIC:
                continue
            width, height = right - left, bottom - top
            if numerals.to_ascii(glyph) == "0" and (
                height < 1.15 * width or height < numerals.ZERO_MIN_HEIGHT
            ):
                continue
            found.append((left, top, right, bottom, numerals.to_ascii(glyph), probability))
    return found


def main() -> None:
    path = Path(sys.argv[1])
    first, last = int(sys.argv[2]), int(sys.argv[3])
    document = pymupdf.open(path)
    counts = {"read": 0, "candidate": 0, "lost": 0, "misread": 0}
    readings = {"read": 0, "candidate": 0}
    invented = {"read": 0, "candidate": 0}
    for number in range(first - 1, min(last, document.page_count)):
        page = document[number]
        found = glyphs(page)
        printed = [
            tuple(value * SCALE for value in token["bbox"])
            for token in number_tokens(page)
            if token["numbers"]
        ]
        for left, top, right, bottom, _glyph, _probability in found:
            middle = ((left + right) / 2, (top + bottom) / 2)
            on_a_number = any(
                x0 <= middle[0] <= x1 and y0 <= middle[1] <= y1 for x0, y0, x1, y1 in printed
            )
            if not on_a_number:
                invented["candidate"] += 1
        for token in number_tokens(page):
            if not token["numbers"]:
                continue
            x0, y0, x1, y1 = (value * SCALE for value in token["bbox"])
            wanted = "".join(numerals.to_ascii(digit) for digit in token["numbers"])
            inside = [
                item
                for item in found
                if x0 - 2 <= (item[0] + item[2]) / 2 <= x1 + 2
                and y0 - 2 <= (item[1] + item[3]) / 2 <= y1 + 2
            ]
            inside.sort(key=lambda item: item[0])
            got = "".join(item[4] for item in inside)
            if got == wanted:
                weak = any(item[5] < numerals.DIGIT_SURE for item in inside)
                counts["candidate" if weak else "read"] += 1
                readings["candidate" if weak else "read"] += 1
            elif len(inside) < len(wanted):
                counts["lost"] += 1
            else:
                counts["misread"] += 1
    total = sum(counts.values())
    print(f"pages {first}-{last} of {path.name}: {total} printed numbers")
    for name in ("read", "candidate", "lost", "misread"):
        share = counts[name] / total if total else 0.0
        print(f"  {name:9s} {counts[name]:4d}  ({share:.3f})")
    print(f"readings on no printed number: {invented['candidate']}")


if __name__ == "__main__":
    main()
