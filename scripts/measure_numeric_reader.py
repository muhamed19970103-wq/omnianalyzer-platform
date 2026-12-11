"""How many of a page's Arabic-Indic numbers come back from each reading path.

DF-08 measures what OCR does with the numerals on a real Arabic page. This
script measures the same thing the same way so two runs can be compared.

Truth is the page's own text layer, with the digits of each run put in the order
they are printed. A numeral run prints left-to-right even inside Arabic text, so
sorting a run's characters by their x position is the reading order; taking the
characters as stored gives the visual order, which is why a plain
``page.get_text()`` turns ٢٠٢٦ into ٦٢٠٢ and ٣٠ into ٠٣.

    python scripts/measure_numeric_reader.py docs/sources/...-ar.pdf 4 7

Columns: the runs on the page, what each path reads, and how many of those runs
the page itself can settle the order of.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pymupdf

from omni.extract.normalize import fold_digits
from omni.extract.numerals import ARABIC_INDIC, EXTENDED_INDIC, read_numbers

ARABIC_AND_EXTENDED = set(ARABIC_INDIC) | set(EXTENDED_INDIC)

RUN = re.compile(r"[٠-٩0-9][٠-٩0-9٬٫.,٪%]*[٠-٩0-9]|[٠-٩0-9]")
DIGITS = set("٠١٢٣٤٥٦٧٨٩")
DPI = 300
SCALE = DPI / 72.0


def truth_runs(page: pymupdf.Page) -> list[str]:
    """Distinct numeric runs on the page, folded, in the order they are printed."""
    runs: list[str] = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            chars: list[dict] = []
            for span in line.get("spans", []):
                chars.extend(span["chars"])
            run: list[dict] = []
            for char in [*chars, {"c": " ", "bbox": None}]:
                if char["c"].isspace() or char["bbox"] is None:
                    if run:
                        ordered = sorted(run, key=lambda item: item["bbox"][0])
                        for token in RUN.findall("".join(item["c"] for item in ordered)):
                            folded = fold_digits(token).strip(".,٬٫%")
                            if folded and folded not in runs:
                                runs.append(folded)
                        run = []
                    continue
                run.append(char)
    return runs


def number_tokens(page: pymupdf.Page) -> list[dict]:
    """Every printed run of digits on the page, with the box it occupies.

    The characters come from the text layer and are ordered by their own x
    position, because a numeral prints left to right even inside Arabic text.
    Each token is ``{"bbox": (x0, y0, x1, y1), "numbers": [digit, ...]}`` in
    points, so a reading can be checked against the number it sits on.
    """
    tokens: list[dict] = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            chars: list[dict] = []
            for span in line.get("spans", []):
                chars.extend(span["chars"])
            current: list[dict] = []
            for char in [*chars, {"c": " ", "bbox": None}]:
                if char["bbox"] is None or char["c"].isspace():
                    if current:
                        ordered = sorted(current, key=lambda item: item["bbox"][0])
                        digits = [item for item in ordered if item["c"] in ARABIC_AND_EXTENDED]
                        if digits:
                            tokens.append(
                                {
                                    "bbox": (
                                        min(item["bbox"][0] for item in digits),
                                        min(item["bbox"][1] for item in digits),
                                        max(item["bbox"][2] for item in digits),
                                        max(item["bbox"][3] for item in digits),
                                    ),
                                    "numbers": [item["c"] for item in digits],
                                }
                            )
                        current = []
                    continue
                current.append(char)
    return tokens


def hits(runs: list[str], text: str) -> int:
    """How many runs appear in ``text`` as whole numbers."""
    folded = fold_digits(text)
    return sum(1 for run in runs if re.search(rf"(?<!\d){re.escape(run)}(?!\d)", folded))


def tesseract_text(page: pymupdf.Page, dpi: int, tessdata: str | None) -> str:
    """One page through tesseract, as text."""
    png = Path("/tmp/_omni_measure_page.png")
    png.write_bytes(page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).tobytes("png"))
    env = {"PATH": "/usr/bin:/bin"}
    if tessdata:
        env["TESSDATA_PREFIX"] = tessdata
    completed = subprocess.run(
        ["tesseract", str(png), "stdout", "-l", "ara+eng", "--psm", "6"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    return completed.stdout


def reader_readings(page: pymupdf.Page) -> tuple[list, list]:
    """The page through the numeral reader: every reading, and the sure ones."""
    pixmap = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    readings = read_numbers(gray, page=page.number, dpi=DPI)
    return readings, [reading for reading in readings if not reading.uncertain]


def main() -> None:
    """Measure the pages named on the command line."""
    if len(sys.argv) < 4:
        print(__doc__)
        raise SystemExit(2)
    path, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    tessdata = sys.argv[4] if len(sys.argv) > 4 else None
    document = pymupdf.open(path)
    print(f"{'page':>4} {'runs':>4} {'tess':>5} {'+rev':>5} {'reader':>6} {'sure':>5}  unsure")
    totals = {"runs": 0, "tess": 0, "rev": 0, "reader": 0, "sure": 0, "unsure": 0}
    for number in range(first - 1, last):
        page = document[number]
        runs = truth_runs(page)
        engine = tesseract_text(page, DPI, tessdata)
        readings, sure = reader_readings(page)
        read_text = " ".join(reading.value for reading in readings)
        sure_text = " ".join(reading.value for reading in sure)
        row = {
            "runs": len(runs),
            "tess": hits(runs, engine),
            "rev": hits(runs, engine + " " + " ".join(token[::-1] for token in engine.split())),
            "reader": hits(runs, read_text),
            "sure": hits(runs, sure_text),
            "unsure": sum(1 for reading in readings if reading.uncertain),
        }
        for key, value in row.items():
            totals[key] += value
        print(
            f"{number + 1:>4} {row['runs']:>4} {row['tess']:>5} {row['rev']:>5} "
            f"{row['reader']:>6} {row['sure']:>5}  {row['unsure']}",
            flush=True,
        )
    print(
        f"{'all':>4} {totals['runs']:>4} {totals['tess']:>5} {totals['rev']:>5} "
        f"{totals['reader']:>6} {totals['sure']:>5}  {totals['unsure']}"
    )
    document.close()


if __name__ == "__main__":
    main()
