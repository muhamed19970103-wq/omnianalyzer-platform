"""Generate invoice-like documents with known values, in both digit scripts.

The point is a test set where the right answer is known by construction, because
the repository's real Arabic PDFs cannot serve: their text layer is unusable as
truth for Latin digits (one of them decodes to `<=+-u WM fD`), and none of them
is an invoice.

Every document carries the fields a real one carries, and the values are written
in one script per document: Western digits (0-9) or Eastern Arabic-Indic
(٠-٩). The two scripts are measured apart and never folded into one number.

    python scripts/make_test_documents.py --out /downloads/generated --count 12
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import pymupdf

FONT = Path(__file__).resolve().parents[1] / "src/omni/ui/fonts/IBMPlexSansArabic-Regular.ttf"
WESTERN = "0123456789"
EASTERN = "٠١٢٣٤٥٦٧٨٩"
FIELDS = (
    "رقم الفاتورة",
    "التاريخ",
    "الإجمالي قبل الضريبة",
    "ضريبة القيمة المضافة",
    "الإجمالي المستحق",
    "الكمية",
    "سعر الوحدة",
)


def value(rng: random.Random, digits: int, script: str) -> str:
    """A number of the given length, written in the chosen script."""
    raw = "".join(str(rng.randint(0, 9)) for _ in range(digits))
    if raw[0] == "0":
        raw = "1" + raw[1:]
    return raw.translate(str.maketrans(WESTERN, script))


def degrade(image: np.ndarray, rng: random.Random) -> np.ndarray:
    """What a scan does to a clean page: noise, blur, a small rotation, JPEG."""
    noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0, 7, image.shape)
    noisy = np.clip(image.astype(np.float32) + noise, 0, 255)
    blurred = noisy.copy()
    for _shift in (1, -1):
        blurred[:, 1:] += noisy[:, :-1] * 0.12
        blurred[:, :-1] += noisy[:, 1:] * 0.12
        blurred[1:, :] += noisy[:-1, :] * 0.12
        blurred[:-1, :] += noisy[1:, :] * 0.12
    return np.clip(blurred / 1.48, 0, 255).astype(np.uint8)


def document(path: Path, script: str, rng: random.Random) -> dict[str, str]:
    """One page with seven labelled fields, and the values it really carries."""
    page_pdf = pymupdf.open()
    page = page_pdf.new_page(width=595, height=842)
    page.insert_text((40, 60), "فاتورة ضريبية", fontsize=20, fontfile=str(FONT), fontname="F0")
    values = {
        "رقم الفاتورة": value(rng, rng.choice((6, 7)), script),
        "التاريخ": f"{value(rng, 2, script)}/{value(rng, 2, script)}/{value(rng, 4, script)}",
        "الإجمالي قبل الضريبة": value(rng, rng.choice((4, 5, 6)), script),
        "ضريبة القيمة المضافة": value(rng, rng.choice((3, 4, 5)), script),
        "الإجمالي المستحق": value(rng, rng.choice((4, 5, 6)), script),
        "الكمية": value(rng, rng.choice((1, 2)), script),
        "سعر الوحدة": value(rng, rng.choice((3, 4)), script),
    }
    top = 120
    for label, text in values.items():
        page.insert_text((40, top), label, fontsize=12, fontfile=str(FONT), fontname="F0")
        page.insert_text((380, top), text, fontsize=12, fontfile=str(FONT), fontname="F0")
        top += 46
    pixmap = page.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    page_pdf.close()
    degraded = degrade(image, rng)
    out = pymupdf.open()
    out_page = out.new_page(width=image.shape[1] * 72 / 300, height=image.shape[0] * 72 / 300)
    out_page.insert_image(out_page.rect, stream=_png(degraded))
    out.save(path, deflate=True)
    out.close()
    return values


def _png(image: np.ndarray) -> bytes:
    """A grayscale PNG without an image library."""
    import struct
    import zlib

    height, width = image.shape
    raw = b"".join(b"\x00" + image[row].tobytes() for row in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("/downloads/generated"))
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--seed", type=int, default=7)
    arguments = parser.parse_args()
    arguments.out.mkdir(parents=True, exist_ok=True)
    # عشوائي لبيانات اختبار قابلة لإعادة التوليد بنفس الـseed، مش مفتاح ولا سر.
    rng = random.Random(arguments.seed)  # noqa: S311
    truth = {}
    for index in range(arguments.count):
        script = EASTERN if index % 3 == 2 else WESTERN
        name = f"invoice-{index:02d}-{'eastern' if script == EASTERN else 'western'}.pdf"
        values = document(arguments.out / name, script, rng)
        truth[name] = {
            "script": "eastern" if script == EASTERN else "western",
            "fields": values,
        }
    (arguments.out / "truth.json").write_text(
        json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"wrote {arguments.count} documents and truth.json into {arguments.out}")


if __name__ == "__main__":
    main()
