"""How many of a page's Arabic-Indic numbers come back from each reading path.

DF-08 measures what OCR does with the numerals on a real Arabic page. This
script measures the same thing the same way so two runs can be compared: the
truth is the page's own text layer, recall is an exact match after folding, and
every number is also classified by whether the page itself decides its order.

    python scripts/measure_arabic_numerals.py docs/sources/...-ar.pdf 4 7

Columns: the runs on the page, what each engine reads, and how many of those runs
the page itself can settle the order of.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pymupdf

from omni.extract.normalize import fold_digits, parse_amount
from omni.extract.ocr import ocr_image_paddle

RUN = re.compile(r"[٠-٩0-9][٠-٩0-9٬٫.,٪%]*[٠-٩0-9]|[٠-٩0-9]")


def truth_runs(page: pymupdf.Page) -> list[str]:
    """Distinct numeric runs on the page, folded, in page order."""
    seen: list[str] = []
    for token in RUN.findall(page.get_text()):
        folded = fold_digits(token).strip(".,٬٫%")
        if folded and folded not in seen:
            seen.append(folded)
    return seen


def hits(runs: list[str], text: str) -> int:
    """How many runs appear in ``text`` as whole numbers."""
    folded = fold_digits(text)
    return sum(1 for run in runs if re.search(rf"(?<!\d){re.escape(run)}(?!\d)", folded))


def order_verdict(token: str) -> str:
    """Whether the page decides this number's order, and which way."""
    if len(token) == 1:
        return "invariant"
    forward, backward = parse_amount(token), parse_amount(token[::-1])
    if forward is not None and backward is None:
        return "logical"
    if backward is not None and forward is None:
        return "visual"
    digits = re.sub(r"\D", "", token)
    if len(digits) == 4:
        forward_year = 1900 <= int(digits) <= 2100
        backward_year = 1900 <= int(digits[::-1]) <= 2100
        if backward_year and not forward_year:
            return "visual"
        if forward_year and not backward_year:
            return "logical"
    return "undetermined"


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


def paddle_text(page: pymupdf.Page, dpi: int) -> str:
    """One page through PaddleOCR's Arabic recogniser, as text."""
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    words, _stats = ocr_image_paddle(pixmap.tobytes("png"), page=page.number, dpi=dpi, lang="ar")
    return " ".join(word.text for word in words)


def paddle_line_crops(page: pymupdf.Page, dpi: int) -> tuple[str, str]:
    """Every line that holds a digit, read on its own: as read, and mirrored."""
    readings: list[str] = []
    mirrors: list[str] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"])
            if not any(char.isdigit() for char in text):
                continue
            rect = pymupdf.Rect(line["bbox"])
            clip = pymupdf.Rect(rect.x0 - 3, rect.y0 - 3, rect.x1 + 3, rect.y1 + 3)
            crop = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, clip=clip)
            words, _stats = ocr_image_paddle(
                crop.tobytes("png"), page=page.number, dpi=dpi, lang="ar"
            )
            read = " ".join(word.text for word in words)
            readings.append(read)
            mirrors.append(" ".join(token[::-1] for token in read.split()))
    return " ".join(readings), " ".join(readings + mirrors)


def main() -> None:
    """Measure the pages named on the command line."""
    if len(sys.argv) < 4:
        print(__doc__)
        raise SystemExit(2)
    path, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    tessdata = sys.argv[4] if len(sys.argv) > 4 else None
    document = pymupdf.open(path)
    print(f"{'page':>4} {'runs':>4} {'tess':>5} {'paddle':>6} {'crops':>5} {'+rev':>5}  order")
    for number in range(first - 1, last):
        page = document[number]
        runs = truth_runs(page)
        verdicts = [order_verdict(run) for run in runs]
        tally = {name: verdicts.count(name) for name in ("logical", "visual", "invariant")}
        straight, mirrored = paddle_line_crops(page, 400)
        print(
            f"{number + 1:>4} {len(runs):>4} {hits(runs, tesseract_text(page, 300, tessdata)):>5} "
            f"{hits(runs, paddle_text(page, 200)):>6} {hits(runs, straight):>5} "
            f"{hits(runs, mirrored):>5}  "
            f"decided={tally['logical'] + tally['visual']} invariant={tally['invariant']} "
            f"undetermined={verdicts.count('undetermined')}",
            flush=True,
        )
    document.close()


if __name__ == "__main__":
    main()
