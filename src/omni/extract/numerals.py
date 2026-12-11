"""Arabic-Indic numerals: read the glyphs, keep every digit's place, say when unsure.

Why this exists. Tesseract's Arabic model cannot read these numerals, and the
reason is not tuning: the unicharset inside ``ara.traineddata`` (85 entries,
``tessdata_fast`` and ``tessdata_best`` alike) carries only ٠ and ١ of the ten
digits, so ٢-٩ have no output to give - every one of them comes back as the
nearest Arabic letter. No dpi, psm, whitelist or preprocessing reaches that.
PaddleOCR carries the digits but loses them in detection.

So the reader works on the shapes. It finds the glyphs itself, classifies each
one against a model trained on real Arabic fonts, groups them into numbers and
keeps, for every digit, the box it came from. A digit the model is not sure of
makes the whole number unsure, and an unsure number is reported as unsure - it
is never rounded into a confident guess.

The reading order is the page's, not the text layer's: a numeral run prints
left-to-right even inside Arabic text, so the digits are read in x order. The
text layer of the same page stores them in visual order, which is why
``٢٠٢٦`` arrives from ``get_text()`` as ``٦٢٠٢``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from omni.extract.models import BBox, Word

ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_INDIC = "۰۱۲۳۴۵۶۷۸۹"
ASCII_DIGITS = "0123456789"
ALL_DIGITS = ASCII_DIGITS + ARABIC_INDIC + EXTENDED_INDIC
TO_ASCII = str.maketrans(ARABIC_INDIC + EXTENDED_INDIC, ASCII_DIGITS * 2)
SEPARATORS = ".,٫٬"

CANVAS = 24
FEATURE_NAMES = "ink-24x24+zoning-8x8+profiles"
MODEL_PATH = Path(__file__).with_name("digit-model.json")

#: The bar a number must clear to be handed over as read. A digit the model is
#: less sure about than this makes its number a candidate instead.
DIGIT_SURE = 0.95
#: A glyph below this is not treated as a digit at all. The default is the
#: permissive one; a caller that would rather say nothing than risk an invented
#: number passes a higher bar. Measured on pages 4-7 of law 151/2026: 0.60
#: reads 38 of 47 runs and invents 9.6% of what it reports, 0.80 reads 36 and
#: invents 6.2%, 0.95 reads 20 and invents none of them. Nothing below this bar
#: is reported at all: a third tier of near-misses would be a guess wearing a
#: label.
DIGIT_MINIMUM = 0.60
MIN_GLYPH_HEIGHT = 5
MAX_GLYPH_ASPECT = 1.4
#: A printed zero is taller than wide; anything squatter is a diacritic dot.
ZERO_MIN_HEIGHT = 8
MODEL_MISSING = (
    "قارئ الأرقام العربية غير مثبت في هذه النسخة: ملف النموذج digit-model.json مش موجود."
)


def to_ascii(text: str) -> str:
    """Every digit script to ASCII, so two readings can be compared."""
    return text.translate(TO_ASCII)


def has_indic_digits(text: str) -> bool:
    """Whether a string carries Arabic-Indic or Persian digits."""
    return any(char in ARABIC_INDIC + EXTENDED_INDIC for char in text)


def printed_form(digits: str, script: str = ARABIC_INDIC) -> str:
    """ASCII digits written back in the script they were printed in."""
    if script == ARABIC_INDIC:
        return digits.translate(str.maketrans(ASCII_DIGITS, ARABIC_INDIC))
    if script == EXTENDED_INDIC:
        return digits.translate(str.maketrans(ASCII_DIGITS, EXTENDED_INDIC))
    return digits


@dataclass(frozen=True, slots=True)
class DigitReading:
    """One glyph: what it says, how sure, and where it sits on the page."""

    digit: str
    glyph: str
    bbox: BBox
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report and the review queue."""
        return {
            "digit": self.digit,
            "glyph": self.glyph,
            "bbox": self.bbox.to_dict(),
            "confidence": round(self.confidence, 4),
        }


@dataclass(frozen=True, slots=True)
class NumberReading:
    """One number on the page, with the digits it was built from."""

    value: str
    text: str
    bbox: BBox
    page: int
    confidence: float
    uncertain: bool
    reason: str = ""
    digits: tuple[DigitReading, ...] = field(default_factory=tuple)

    @property
    def tier(self) -> str:
        """``read`` when every digit cleared the bar, else ``candidate``.

        Two tiers, not one bar: the numbers the reader is sure of came back
        without a single invented one on the measured pages, and the ones it is
        not sure of are worth showing with their place on the page so a person
        can look. A candidate is never presented as read.
        """
        return "candidate" if self.uncertain else "read"

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "value": self.value,
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "page": self.page,
            "confidence": round(self.confidence, 4),
            "tier": self.tier,
            "uncertain": self.uncertain,
            "reason": self.reason,
            "digits": [digit.to_dict() for digit in self.digits],
        }

    def as_word(self) -> Word:
        """The reading as a word the extraction pipeline already understands."""
        return Word(text=self.text, bbox=self.bbox, page=self.page, confidence=self.confidence)


def normalise(pixels: np.ndarray) -> np.ndarray | None:
    """A glyph cut down to its ink, centred on a fixed canvas, 0..1 ink.

    Nothing here depends on the font size on the page: two renderings of the
    same digit at different sizes land on the same canvas.
    """
    ink = pixels < 160
    if not ink.any():
        return None
    rows = np.where(ink.any(axis=1))[0]
    columns = np.where(ink.any(axis=0))[0]
    crop = pixels[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1]
    height, width = crop.shape
    if height < 3 or width < 2:
        return None
    scale = (CANVAS - 4) / max(height, width)
    target = (
        max(1, round(width * scale)),
        max(1, round(height * scale)),
    )
    resized = _resize(crop.astype(np.float32), target)
    canvas = np.full((CANVAS, CANVAS), 255.0, dtype=np.float32)
    top = (CANVAS - resized.shape[0]) // 2
    left = (CANVAS - resized.shape[1]) // 2
    canvas[top : top + resized.shape[0], left : left + resized.shape[1]] = resized
    return (255.0 - canvas) / 255.0


def _resize(image: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Bilinear resize without an imaging dependency the OCR path may not have."""
    height, width = image.shape
    target_width, target_height = size
    rows = np.clip((np.arange(target_height) + 0.5) * height / target_height - 0.5, 0, height - 1)
    columns = np.clip((np.arange(target_width) + 0.5) * width / target_width - 0.5, 0, width - 1)
    top = np.floor(rows).astype(int)
    bottom = np.minimum(top + 1, height - 1)
    left = np.floor(columns).astype(int)
    right = np.minimum(left + 1, width - 1)
    row_weight = (rows - top)[:, None]
    column_weight = (columns - left)[None, :]
    return (
        image[np.ix_(top, left)] * (1 - row_weight) * (1 - column_weight)
        + image[np.ix_(bottom, left)] * row_weight * (1 - column_weight)
        + image[np.ix_(top, right)] * (1 - row_weight) * column_weight
        + image[np.ix_(bottom, right)] * row_weight * column_weight
    )


def zoning(canvas: np.ndarray) -> np.ndarray:
    """Ink density over an 8x8 grid: shape without the pixels' own noise."""
    blocks = canvas.reshape(8, CANVAS // 8, 8, CANVAS // 8).mean(axis=(1, 3))
    return blocks.ravel()


def features(canvas: np.ndarray) -> np.ndarray:
    """The vector the model reads: ink, coarse shape, and both projections."""
    profiles = np.concatenate([canvas.mean(axis=0), canvas.mean(axis=1)])
    vector = np.concatenate([canvas.ravel(), zoning(canvas) * 2.0, profiles * 1.5])
    return vector


@lru_cache(maxsize=1)
def load_model() -> dict[str, Any] | None:
    """The trained weights, or None when the build shipped without them."""
    if not MODEL_PATH.exists():
        return None
    payload = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    return {
        "classes": payload["classes"],
        "weights": np.asarray(payload["weights"], dtype=np.float64),
        "bias": np.asarray(payload["bias"], dtype=np.float64),
        # Fitted by scripts/calibrate_numeric_reader.py: the model was under
        # confident in the middle of its range, so a confident bar was throwing
        # away glyphs it had read right. One number, measured, not guessed.
        "temperature": float(payload.get("temperature", 1.0)),
    }


def classify(canvas: np.ndarray, model: dict[str, Any]) -> tuple[str, float]:
    """The most likely character for a glyph, and the model's probability."""
    vector = features(canvas)
    logits = (model["weights"].T @ vector + model["bias"]) / model.get("temperature", 1.0)
    logits -= logits.max()
    probabilities = np.exp(logits)
    probabilities /= probabilities.sum()
    best = int(probabilities.argmax())
    return model["classes"][best], float(probabilities[best])


def _binarise(gray: np.ndarray) -> np.ndarray:
    """Ink as True, with the threshold taken from the page itself."""
    try:
        import cv2  # noqa: PLC0415 - the OCR path already treats OpenCV as optional

        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    except Exception:
        threshold = float(gray.mean()) - 0.5 * float(gray.std())
        return gray < threshold
    return binary > 0


def _components(binary: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Glyph-sized connected boxes, as (x0, y0, x1, y1) in pixels."""
    try:
        import cv2  # noqa: PLC0415

        count, _, stats, _ = cv2.connectedComponentsWithStats(
            binary.astype(np.uint8), connectivity=8
        )
        boxes = []
        for index in range(1, count):
            x, y, width, height, area = (int(value) for value in stats[index])
            if height < MIN_GLYPH_HEIGHT or area < 8:
                continue
            if width / max(height, 1) > MAX_GLYPH_ASPECT:
                continue
            boxes.append((x, y, x + width, y + height))
    except Exception:
        return _components_slow(binary)
    return boxes


def _components_slow(binary: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Union-find labelling, for a build without OpenCV."""
    height, width = binary.shape
    parent = list(range(height * width))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(first: int, second: int) -> None:
        first, second = find(first), find(second)
        if first != second:
            parent[second] = first

    for row in range(height):
        for column in range(width):
            if not binary[row, column]:
                continue
            here = row * width + column
            for delta_row, delta_column in ((-1, 0), (0, -1), (-1, -1), (-1, 1)):
                other_row, other_column = row + delta_row, column + delta_column
                if (
                    0 <= other_row < height
                    and 0 <= other_column < width
                    and binary[other_row, other_column]
                ):
                    union(here, other_row * width + other_column)
    boxes: dict[int, list[int]] = {}
    for row in range(height):
        for column in range(width):
            if not binary[row, column]:
                continue
            root = find(row * width + column)
            box = boxes.setdefault(root, [column, row, column, row])
            box[0] = min(box[0], column)
            box[1] = min(box[1], row)
            box[2] = max(box[2], column)
            box[3] = max(box[3], row)
    return [
        (x0, y0, x1 + 1, y1 + 1)
        for x0, y0, x1, y1 in boxes.values()
        if (y1 - y0 + 1) >= MIN_GLYPH_HEIGHT
        and (x1 - x0 + 1) / max(y1 - y0 + 1, 1) <= MAX_GLYPH_ASPECT
    ]


def _waist(crop: np.ndarray) -> np.ndarray:
    """Widest ink stroke at each column: the distance transform, column maximum.

    Two digits that share ink are joined by a thin bridge, so the column that
    carries the bridge is a local minimum of this curve even when no column is
    empty. Cutting at the emptiest column instead (what this did before) only
    works when the digits happen to leave a gap, which is why glued pairs came
    out as one wide glyph and were read as a digit that is not there.
    """
    ink = crop.astype(np.uint8)
    try:
        import cv2  # noqa: PLC0415

        return cv2.distanceTransform(ink, cv2.DIST_L2, 3).max(axis=0)
    except Exception:
        # Two passes of the chamfer distance, for a build without OpenCV.
        height, width = ink.shape
        far = float(height + width)
        distance = np.where(ink > 0, far, 0.0)
        for row in range(height):
            for column in range(width):
                if distance[row, column] == 0.0:
                    continue
                best = distance[row, column]
                for delta_row, delta_column, cost in (
                    (-1, -1, 1.4142),
                    (-1, 0, 1.0),
                    (-1, 1, 1.4142),
                    (0, -1, 1.0),
                ):
                    other_row, other_column = row + delta_row, column + delta_column
                    if 0 <= other_row < height and 0 <= other_column < width:
                        best = min(best, distance[other_row, other_column] + cost)
                distance[row, column] = best
        for row in range(height - 1, -1, -1):
            for column in range(width - 1, -1, -1):
                if distance[row, column] == 0.0:
                    continue
                best = distance[row, column]
                for delta_row, delta_column, cost in (
                    (1, 1, 1.4142),
                    (1, 0, 1.0),
                    (1, -1, 1.4142),
                    (0, 1, 1.0),
                ):
                    other_row, other_column = row + delta_row, column + delta_column
                    if 0 <= other_row < height and 0 <= other_column < width:
                        best = min(best, distance[other_row, other_column] + cost)
                distance[row, column] = best
        return distance.max(axis=0)


def _split_touching(
    gray: np.ndarray, box: tuple[int, int, int, int]
) -> list[tuple[int, int, int, int]]:
    """Cut glued digits apart at the narrowest waist between them."""
    x0, y0, x1, y1 = box
    height = y1 - y0
    width = x1 - x0
    if height < MIN_GLYPH_HEIGHT or width / max(height, 1) <= 1.15:
        return [box]
    crop = gray[y0:y1, x0:x1]
    ink = crop < 160
    if not ink.any():
        return [box]
    waist = _waist(ink)
    low = max(2, int(0.2 * width))
    high = min(width - 3, int(0.8 * width))
    if high <= low:
        return [box]
    cut = low + int(np.argmin(waist[low:high]))
    shoulder = min(waist[:cut].max(initial=0.0), waist[cut:].max(initial=0.0))
    # The waist has to be clearly narrower than the strokes it separates, or
    # this is one wide glyph and cutting it would invent two.
    if shoulder <= 0 or waist[cut] > 0.72 * shoulder:
        return [box]
    if ink[:, cut].sum() > 0.9 * height:
        return [box]
    left = (x0, y0, x0 + cut, y1)
    right = (x0 + cut, y0, x1, y1)
    pieces: list[tuple[int, int, int, int]] = []
    for piece in (left, right):
        piece_width = piece[2] - piece[0]
        if piece_width < 2:
            return [box]
        pieces.extend(_split_touching(gray, piece))
    return pieces


def _group(boxes: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Digits that belong to one number: same line, close together, in order."""
    ordered = sorted(boxes, key=lambda item: (item["y0"], item["x0"]))
    runs: list[list[dict[str, Any]]] = []
    for glyph in ordered:
        height = max(glyph["y1"] - glyph["y0"], 1)
        placed = False
        for run in runs:
            last = run[-1]
            last_height = max(last["y1"] - last["y0"], 1)
            middle = (glyph["y0"] + glyph["y1"]) / 2
            last_middle = (last["y0"] + last["y1"]) / 2
            if abs(middle - last_middle) > 0.55 * max(height, last_height):
                continue
            # Measure the gap against the taller of the two: a zero is a small
            # dot, and judging the space after it by its own height tore ٢٠٢٦
            # into ٢ and ٢٦.
            reach = max(height, last_height)
            gap = glyph["x0"] - last["x1"]
            if -0.6 * reach <= gap <= 1.20 * reach:
                run.append(glyph)
                placed = True
                break
        if not placed:
            runs.append([glyph])
    return runs


def read_numbers(
    gray: np.ndarray,
    *,
    page: int = 0,
    dpi: int = 300,
    region: tuple[int, int, int, int] | None = None,
    minimum: float | None = None,
) -> list[NumberReading]:
    """Every Arabic-Indic number in a page image, each digit with its own box.

    ``region`` limits the search to one window of the page, in pixels, so a word
    box the OCR engine already found can be read on its own. ``minimum`` raises
    the bar a glyph has to clear to count as a digit at all; a reader that must
    never invent a number passes 0.9.
    """
    bar = DIGIT_MINIMUM if minimum is None else minimum
    model = load_model()
    if model is None:
        raise NumeralsUnavailableError(MODEL_MISSING)
    if region is not None:
        x0, y0, x1, y1 = region
        gray = gray[y0:y1, x0:x1]
    else:
        x0, y0 = 0, 0
    binary = _binarise(gray)
    boxes: list[tuple[int, int, int, int]] = []
    for box in _components(binary):
        boxes.extend(_split_touching(gray, box))
    scale = 72.0 / dpi
    kept: list[dict[str, Any]] = []
    for box in boxes:
        left, top, right, bottom = box
        canvas = normalise(gray[top:bottom, left:right])
        if canvas is None:
            continue
        glyph, probability = classify(canvas, model)
        if glyph not in ARABIC_INDIC and glyph not in EXTENDED_INDIC:
            continue
        if probability < bar:
            continue
        # A zero is a dot, and this page is full of dots: tashkeel, hamza, the
        # dot of a letter. Those are square and small; a printed zero is taller
        # than it is wide. Without this the reader reports a confident zero for
        # every diacritic on the page, which is where the invented numbers came
        # from - 247 of them on one page of the tax law.
        if to_ascii(glyph) == "0":
            width, height = right - left, bottom - top
            if height < 1.15 * width or height < ZERO_MIN_HEIGHT:
                continue
        kept.append(
            {
                "glyph": glyph,
                "probability": probability,
                "x0": left + x0,
                "y0": top + y0,
                "x1": right + x0,
                "y1": bottom + y0,
            }
        )
    readings: list[NumberReading] = []
    for run in _group(kept):
        digits = sorted(run, key=lambda item: item["x0"])
        # A single ٠ is a dot, and a page is full of dots: tashkeel, hamza,
        # the dot of a letter. A lone one is not a number; two digits or a
        # digit that is not a dot are.
        if len(digits) == 1 and to_ascii(digits[0]["glyph"]) == "0":
            continue
        value = "".join(to_ascii(item["glyph"]) for item in digits)
        script = (
            ARABIC_INDIC
            if all(item["glyph"] in ARABIC_INDIC for item in digits)
            else EXTENDED_INDIC
        )
        confidence = min(item["probability"] for item in digits)
        weak = [item for item in digits if item["probability"] < DIGIT_SURE]
        reason = ""
        if weak:
            reason = "low_confidence"
        readings.append(
            NumberReading(
                value=value,
                text=printed_form(value, script),
                bbox=BBox(
                    min(item["x0"] for item in digits) * scale,
                    min(item["y0"] for item in digits) * scale,
                    max(item["x1"] for item in digits) * scale,
                    max(item["y1"] for item in digits) * scale,
                ),
                page=page,
                confidence=round(confidence, 4),
                uncertain=bool(reason),
                reason=reason,
                digits=tuple(
                    DigitReading(
                        digit=to_ascii(item["glyph"]),
                        glyph=item["glyph"],
                        bbox=BBox(
                            item["x0"] * scale,
                            item["y0"] * scale,
                            item["x1"] * scale,
                            item["y1"] * scale,
                        ),
                        confidence=round(item["probability"], 4),
                    )
                    for item in digits
                ),
            )
        )
    return readings


class NumeralsUnavailableError(Exception):
    """Raised when the digit model is not part of this build."""


def merge_into_words(words: list[Word], readings: list[NumberReading]) -> list[Word]:
    """Put the reader's numbers where the engine's wrong ones were.

    A word the reader covers is dropped when it holds no letters - the engine's
    reading of those characters is what this replaces. A word that mixes letters
    and digits is kept, because the letters around a number are still right, and
    the number arrives beside it as its own word.
    """
    if not readings:
        return list(words)
    kept: list[Word] = []
    for word in words:
        covered = any(_covers(reading.bbox, word.bbox) for reading in readings)
        letters = any(character.isalpha() for character in word.text)
        if covered and not letters:
            continue
        kept.append(word)
    kept.extend(reading.as_word() for reading in readings)
    return kept


def _covers(reading: BBox, word: BBox) -> bool:
    """Whether a reading sits inside a word box closely enough to replace it."""
    overlap_x = min(reading.x1, word.x1) - max(reading.x0, word.x0)
    overlap_y = min(reading.y1, word.y1) - max(reading.y0, word.y0)
    if overlap_x <= 0 or overlap_y <= 0:
        return False
    reading_area = max(reading.width * reading.height, 1e-6)
    return (overlap_x * overlap_y) / reading_area >= 0.6
