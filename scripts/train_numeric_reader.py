"""Train the Arabic-Indic digit reader and score it on real pages.

Why a model at all: the Arabic traineddata Tesseract ships carries only ٠ and ١
in its unicharset (85 entries), so ٢-٩ cannot come out of it at any dpi, psm or
whitelist. The glyphs are not the problem - they are clean and unambiguous on
the page - so the reader here works on the shapes themselves.

The training set is rendered digits from real Arabic fonts, plus Arabic letters
harvested from the real documents in ``docs/sources`` so the model can say "this
is not a digit". Scoring is leave-one-document-out over those documents: a page
the model never saw, labelled by the page's own text layer.

    python scripts/train_numeric_reader.py            # train and write the model
    python scripts/train_numeric_reader.py --evaluate # score only, write nothing
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from omni.extract.numerals import (  # noqa: E402  - the reader owns the features
    CANVAS,
    FEATURE_NAMES,
    features,
    normalise,
)

SOURCES = ROOT / "docs" / "sources"
DOCUMENTS = (
    "eg-income-tax-law-151-2026-ar.pdf",
    "eg-income-tax-law-7-2024-ar.pdf",
    "eg-vat-law-149-2026-ar.pdf",
    "eg-laws-149-150-151-2026-corrigendum-ar.pdf",
)
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
NOT_A_DIGIT = "?"
DPI = 300
SCALE = DPI / 72.0
PAGES = 4
MODEL_PATH = ROOT / "src" / "omni" / "extract" / "digit-model.json"
SHIPPED_FONT = ROOT / "src" / "omni" / "ui" / "fonts" / "IBMPlexSansArabic-Regular.ttf"
FONT_DIRS = ("/usr/share/fonts/truetype/noto", "C:/Windows/Fonts")


def fonts() -> list[str]:
    """Every Arabic-capable font this machine has, plus the one the app ships."""
    found = [str(SHIPPED_FONT)] if SHIPPED_FONT.exists() else []
    for folder in FONT_DIRS:
        path = Path(folder)
        if not path.is_dir():
            continue
        for font in sorted(path.glob("*.ttf")):
            name = font.name.lower()
            if any(
                word in name for word in ("arabic", "naskh", "kufi", "arial", "tahoma", "times")
            ):
                found.append(str(font))
    return found


def render(font_path: str, size: int, text: str) -> np.ndarray | None:
    """One line of text as a grayscale array at the page's own dpi."""
    document = pymupdf.open()
    page = document.new_page(width=160, height=160)
    try:
        page.insert_text((30, 80), text, fontsize=size, fontfile=font_path, fontname="F0")
    except Exception:
        document.close()
        return None
    pixmap = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    array = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    document.close()
    return array


def digit_templates() -> tuple[np.ndarray, list[str]]:
    """Rendered digits, with the ways a scan degrades them."""
    vectors, labels = [], []
    for font_path in fonts():
        for size in (10, 13, 17):
            for digit in ARABIC_DIGITS:
                gray = render(font_path, size, digit)
                if gray is None:
                    continue
                base = Image.fromarray(gray)
                # A page is not a font render: ink spreads, paper shows through,
                # and a scanner softens every edge. Training only on crisp
                # renders left real digits scoring 0.8-0.9, which is the band a
                # confident bar has to cut through.
                small = base.resize((max(1, base.width // 3), max(1, base.height // 3)))
                soft = small.resize(base.size, Image.BICUBIC)
                noisy = np.asarray(base).astype(np.int16)
                noise = np.random.default_rng(11).normal(0, 16, noisy.shape)
                for variant in (
                    np.asarray(base),
                    np.asarray(base.filter(ImageFilter.GaussianBlur(0.8))),
                    np.asarray(base.rotate(1.5, resample=Image.BICUBIC, fillcolor=255)),
                    np.asarray(soft.filter(ImageFilter.GaussianBlur(0.4))),
                    np.clip(noisy + noise, 0, 255).astype(np.uint8),
                ):
                    canvas = normalise(variant)
                    if canvas is not None:
                        vectors.append(features(canvas))
                        labels.append(digit)
    return np.stack(vectors), labels


def harvest(document: Path) -> tuple[list[np.ndarray], list[str]]:
    """Glyphs cut from a real page, labelled by the page's own text layer."""
    canvases, labels = [], []
    pdf = pymupdf.open(document)
    for number in range(min(PAGES, pdf.page_count)):
        page = pdf[number]
        pixmap = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
        gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    for char in span["chars"]:
                        x0, y0, x1, y1 = (value * SCALE for value in char["bbox"])
                        box = (int(x0) - 1, int(y0) - 1, int(x1) + 1, int(y1) + 1)
                        if box[2] - box[0] < 4 or box[3] - box[1] < 5:
                            continue
                        crop = gray[max(0, box[1]) : box[3], max(0, box[0]) : box[2]]
                        if crop.size == 0:
                            continue
                        canvas = normalise(crop)
                        if canvas is None:
                            continue
                        is_digit = char["c"] in ARABIC_DIGITS
                        canvases.append(features(canvas))
                        labels.append(char["c"] if is_digit else NOT_A_DIGIT)
    pdf.close()
    return canvases, labels


def softmax_fit(
    x: np.ndarray, labels: list[str], classes: list[str], epochs: int = 260
) -> tuple[np.ndarray, np.ndarray]:
    """Plain multinomial logistic regression: small, deterministic, no extra dependency."""
    index = {name: position for position, name in enumerate(classes)}
    targets = np.zeros((len(labels), len(classes)))
    for row, label in enumerate(labels):
        targets[row, index[label]] = 1.0
    weights = np.zeros((x.shape[1], len(classes)))
    bias = np.zeros(len(classes))
    rate, decay = 0.6, 1e-4
    for _ in range(epochs):
        logits = x @ weights + bias
        logits -= logits.max(axis=1, keepdims=True)
        probabilities = np.exp(logits)
        probabilities /= probabilities.sum(axis=1, keepdims=True)
        error = (probabilities - targets) / len(labels)
        weights -= rate * (x.T @ error + decay * weights)
        bias -= rate * error.sum(axis=0)
    return weights, bias


def softmax_predict(x: np.ndarray, weights: np.ndarray, bias: np.ndarray) -> np.ndarray:
    logits = x @ weights + bias
    logits -= logits.max(axis=1, keepdims=True)
    probabilities = np.exp(logits)
    return probabilities / probabilities.sum(axis=1, keepdims=True)


def evaluate() -> dict:
    """Leave one document out: train on the rest, read the held-out page's digits."""
    per_document: dict[str, tuple[list[np.ndarray], list[str]]] = {}
    for name in DOCUMENTS:
        path = SOURCES / name
        if path.exists():
            per_document[name] = harvest(path)
    print("harvested:", {name: len(labels) for name, (_, labels) in per_document.items()})

    digits_x, digits_y = digit_templates()
    total = correct = 0
    correct_when_sure = sure = 0
    for held_out, (vectors, labels) in per_document.items():
        letters_x, letters_y = [], []
        for name, (other_x, other_y) in per_document.items():
            if name == held_out:
                continue
            letters_x.extend(other_x)
            letters_y.extend(other_y)
        train_x = np.vstack([digits_x] + ([np.stack(letters_x)] if letters_x else []))
        train_y = digits_y + letters_y
        classes = [*list(ARABIC_DIGITS), NOT_A_DIGIT]
        weights, bias = softmax_fit(train_x, train_y, classes)
        held_x = np.stack(vectors)
        probabilities = softmax_predict(held_x, weights, bias)
        guesses = [classes[index] for index in probabilities.argmax(axis=1)]
        confidence = probabilities.max(axis=1)
        for label, guess, score in zip(labels, guesses, confidence, strict=False):
            if label == NOT_A_DIGIT:
                continue
            total += 1
            correct += guess == label
            if score >= 0.9:
                sure += 1
                correct_when_sure += guess == label
        digits_total = sum(1 for truth in labels if truth != NOT_A_DIGIT)
        digits_right = sum(
            1
            for truth, said in zip(labels, guesses, strict=False)
            if truth != NOT_A_DIGIT and said == truth
        )
        print(f"  {held_out:44s} digits {digits_total:4d}  accuracy {digits_right}/{digits_total}")
    result = {
        "digit_accuracy": round(correct / total, 4) if total else 0.0,
        "glyphs": total,
        "sure_precision": round(correct_when_sure / sure, 4) if sure else 0.0,
        "sure_share": round(sure / total, 4) if total else 0.0,
    }
    print(result)
    return result


def train() -> None:
    digits_x, digits_y = digit_templates()
    letters_x, letters_y = [], []
    for name in DOCUMENTS:
        path = SOURCES / name
        if path.exists():
            other_x, other_y = harvest(path)
            letters_x.extend(other_x)
            letters_y.extend(other_y)
    train_x = np.vstack([digits_x] + ([np.stack(letters_x)] if letters_x else []))
    train_y = digits_y + letters_y
    classes = [*list(ARABIC_DIGITS), NOT_A_DIGIT]
    weights, bias = softmax_fit(train_x, train_y, classes)
    payload = {
        "version": 1,
        "canvas": CANVAS,
        "feature": FEATURE_NAMES,
        "classes": classes,
        "weights": np.round(weights, 5).tolist(),
        "bias": np.round(bias, 5).tolist(),
        "trained": {
            "rendered_digits": len(digits_y),
            "real_glyphs": len(letters_y),
            "fonts": [Path(path).name for path in fonts()],
            "documents": [name for name in DOCUMENTS if (SOURCES / name).exists()],
        },
    }
    MODEL_PATH.write_text(json.dumps(payload), encoding="utf-8")
    print(f"wrote {MODEL_PATH} ({MODEL_PATH.stat().st_size} bytes), classes={classes}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluate", action="store_true", help="score only; write nothing")
    arguments = parser.parse_args()
    if arguments.evaluate:
        evaluate()
    else:
        train()
