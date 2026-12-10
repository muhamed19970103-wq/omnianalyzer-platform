"""OCR: render, clean, recognise, and report confidence honestly.

Two engines are supported and both run outside the pipeline process, so a crash
or an out-of-memory kill in the recogniser cannot take the pipeline down:

* ``tesseract`` - the system binary, driven through its tsv output.
* ``paddle`` - PaddleOCR, which reads Arabic labels that Tesseract reorders. It
  is far heavier (about 1.2 GB resident) and is only used when asked for.

Preprocessing matters for Tesseract: grayscale, denoise, deskew, then Otsu
binarisation. PaddleOCR brings its own preprocessing, so it is handed the plain
grayscale render. Every word keeps the confidence its engine reported; nothing
is invented for words the engine did not report.
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf

from omni.core.exceptions import OmniError
from omni.extract.models import BBox, Word
from omni.extract.workers import register

TESSERACT = shutil.which("tesseract") or ""
DEFAULT_LANG = "ara+eng"
DEFAULT_PSM = 6
MAX_SKEW_DEGREES = 8.0
MIN_SKEW_DEGREES = 0.3
SMALL_IMAGE_PIXELS = 4_000_000


class OcrError(OmniError):
    """Raised when the OCR engine is missing or fails."""

    def __init__(
        self, message: str, *, code: str = "OMNI-EXT-030", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


#: What the interface says when the imaging library behind OCR is missing. The
#: rest of the program opens without it: OCR is one feature, not the app.
OCR_UNAVAILABLE = "محرك OCR غير متاح في هذه النسخة: مكتبة الصور OpenCV غير مثبتة."


@lru_cache(maxsize=1)
def cv2_available() -> bool:
    """Whether the imaging library OCR preprocesses with can be imported."""
    try:
        import cv2  # noqa: F401, PLC0415 - the import is the probe
    except Exception:
        return False
    return True


def _cv2() -> Any:
    """The imaging library, imported on first use.

    Startup never needs it, so a build that ships without it still opens: only
    the OCR path refuses, and it says why in Arabic instead of raising a
    traceback the user cannot read.
    """
    try:
        import cv2  # noqa: PLC0415 - optional at import time, required to recognise a page
    except Exception as error:
        raise OcrError(OCR_UNAVAILABLE, code="OMNI-EXT-030") from error
    return cv2


@dataclass(frozen=True, slots=True)
class PreprocessOptions:
    """What to do to the image before the recogniser sees it."""

    deskew: bool = True
    denoise: bool = True
    binarize: bool = True
    scale: float = 1.0


def tessdata_dir() -> Path | None:
    """Where the language files live, if a directory was prepared."""
    configured = os.environ.get("OMNI_TESSDATA")
    if configured and Path(configured).is_dir():
        return Path(configured)
    default = Path.home() / "tessdata"
    if default.is_dir():
        return default
    return None


@lru_cache(maxsize=1)
def available_languages() -> tuple[str, ...]:
    """Languages the installed Tesseract can actually load."""
    if not TESSERACT:
        return ()
    env = dict(os.environ)
    directory = tessdata_dir()
    if directory is not None:
        env["TESSDATA_PREFIX"] = str(directory)
    try:
        result = subprocess.run(
            [TESSERACT, "--list-langs"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return tuple(line for line in lines if " " not in line and not line.endswith(":"))


def engine_info() -> dict[str, Any]:
    """What the OCR path can do on this machine, stated plainly."""
    languages = available_languages()
    return {
        "engine": "tesseract" if TESSERACT else "none",
        "path": TESSERACT,
        "languages": list(languages),
        "arabic": "ara" in languages,
        "tessdata": str(tessdata_dir()) if tessdata_dir() else "",
        "paddle": paddle_available(),
        "opencv": cv2_available(),
    }


PADDLE_DET = "PP-OCRv5_mobile_det"
PADDLE_REC_AR = "arabic_PP-OCRv5_mobile_rec"
PADDLE_REC_LATIN = "PP-OCRv5_mobile_rec"


@lru_cache(maxsize=1)
def paddle_available() -> bool:
    """Whether PaddleOCR is importable on this machine."""
    try:
        import paddleocr  # noqa: F401, PLC0415 - the import is the probe
    except Exception:
        return False
    return True


_PADDLE_ENGINES: dict[str, Any] = {}


def _paddle_engine(lang: str) -> Any:
    """Build (once per language) the PaddleOCR engine this run will reuse."""
    key = "ar" if lang.startswith("ar") else "en"
    engine = _PADDLE_ENGINES.get(key)
    if engine is None:
        from paddleocr import PaddleOCR  # noqa: PLC0415 - optional dependency

        settings: dict[str, Any] = {
            "lang": key,
            "text_detection_model_name": PADDLE_DET,
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
            # mkldnn raised NotImplementedError on this paddle build; the
            # measured cost of turning it off is included in the report.
            "enable_mkldnn": False,
        }
        if key == "ar":
            # The default recogniser reads digits and drops the Arabic words.
            settings["text_recognition_model_name"] = PADDLE_REC_AR
        else:
            settings["text_recognition_model_name"] = PADDLE_REC_LATIN
        engine = PaddleOCR(**settings)
        _PADDLE_ENGINES[key] = engine
    return engine


def ocr_image_paddle(
    image_bytes: bytes, *, page: int = 0, dpi: int = 150, lang: str = "ara+eng"
) -> tuple[list[Word], dict[str, Any]]:
    """Recognise one rendered page with PaddleOCR.

    Each detected text box becomes one Word whose text may contain spaces. That
    matters for Arabic: PaddleOCR returns the line in logical order, while
    word-level grouping of a Tesseract result splits shaped Arabic into
    fragments and loses the label.
    """
    from omni.commercial.guards import require_ocr  # noqa: PLC0415 - see guards

    require_ocr()
    if not paddle_available():
        raise OcrError(
            "PaddleOCR is not installed on this machine",
            code="OMNI-EXT-033",
            context={"engine": "paddle"},
        )
    cv2 = _cv2()

    # PaddleOCR expects an HWC image; a 2-D grayscale array fails inside predict.
    try:
        array = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    except Exception as error:
        raise OcrError(
            "the rendered page is not a readable image",
            code="OMNI-EXT-031",
            context={"reason": f"{type(error).__name__}: {error}"[:200]},
        ) from error
    if array is None:
        raise OcrError("the rendered page is not a readable image", code="OMNI-EXT-031")
    engine = _paddle_engine(lang)
    started = time.perf_counter()
    try:
        results = engine.predict(array)
    except Exception as exc:
        raise OcrError(
            "PaddleOCR failed on this page",
            code="OMNI-EXT-036",
            context={"page": page, "reason": f"{type(exc).__name__}: {exc}"[:200]},
        ) from exc
    scale = 72.0 / dpi
    words: list[Word] = []
    for result in results:
        data = result if isinstance(result, dict) else getattr(result, "json", {})
        data = data.get("res", data) if isinstance(data, dict) else {}
        # PaddleOCR returns numpy arrays here, and ``array or []`` raises
        # "truth value of an array is ambiguous", so test for None explicitly.
        texts = data.get("rec_texts")
        scores = data.get("rec_scores")
        boxes = data.get("rec_boxes")
        if boxes is None:
            boxes = data.get("rec_polys")
        texts = [] if texts is None else texts
        scores = [] if scores is None else scores
        boxes = [] if boxes is None else boxes
        for text, score, box in zip(texts, scores, boxes, strict=False):
            clean = str(text).strip()
            if not clean:
                continue
            points = np.asarray(box, dtype=float).reshape(-1, 2)
            x0, y0 = points.min(axis=0)
            x1, y1 = points.max(axis=0)
            words.append(
                Word(
                    text=clean,
                    bbox=BBox(x0 * scale, y0 * scale, x1 * scale, y1 * scale),
                    page=page,
                    confidence=float(score),
                )
            )
    statistics = {
        "engine": "paddleocr",
        "words": len(words),
        "mean_confidence": round(sum(w.confidence or 0.0 for w in words) / len(words), 4)
        if words
        else 0.0,
        "dpi": dpi,
        "lang": lang,
        "seconds": round(time.perf_counter() - started, 2),
    }
    return words, statistics


def ocr_pdf_page_paddle(
    page: pymupdf.Page, number: int, *, dpi: int = 150, lang: str = "ara+eng"
) -> tuple[list[Word], dict[str, Any]]:
    """Render one PDF page and recognise it with PaddleOCR."""
    from omni.commercial.guards import require_ocr  # noqa: PLC0415 - see guards

    require_ocr()
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return ocr_image_paddle(pixmap.tobytes("png"), page=number, dpi=dpi, lang=lang)


def _decode(image_bytes: bytes) -> np.ndarray:
    """Decode image bytes, or refuse them with a code.

    ``cv2.imdecode`` returns None for bytes it cannot parse but *raises*
    ``cv2.error`` for an empty buffer ("!buf.empty() in function 'imdecode_'"),
    and that raw exception reached the caller instead of a refusal: a fuzz case
    with zero bytes crashed the reader path instead of being refused. Both
    outcomes are the same answer to the user, so both take OMNI-EXT-031.
    """
    cv2 = _cv2()
    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    try:
        image = cv2.imdecode(buffer, cv2.IMREAD_GRAYSCALE)
    except Exception as error:
        raise OcrError(
            "the rendered page is not a readable image",
            code="OMNI-EXT-031",
            context={"reason": f"{type(error).__name__}: {error}"[:200]},
        ) from error
    if image is None:
        raise OcrError("the rendered page is not a readable image", code="OMNI-EXT-031")
    return image


def _skew_angle(image: np.ndarray) -> float:
    """Estimate the page skew from the text mask, in degrees."""
    cv2 = _cv2()
    inverted = cv2.bitwise_not(image)
    threshold = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    coordinates = np.column_stack(np.where(threshold > 0))
    if coordinates.shape[0] < 50:
        return 0.0
    angle = cv2.minAreaRect(coordinates.astype(np.float32))[-1]
    if angle > 45:
        angle -= 90
    return float(angle)


def _rotate(image: np.ndarray, angle: float) -> np.ndarray:
    cv2 = _cv2()
    height, width = image.shape[:2]
    centre = (width / 2, height / 2)
    matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
    return cv2.warpAffine(
        image, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def preprocess(
    image_bytes: bytes, options: PreprocessOptions | None = None
) -> tuple[bytes, dict[str, Any]]:
    """Clean an image for OCR and report exactly what was done to it."""
    settings = options or PreprocessOptions()
    cv2 = _cv2()
    image = _decode(image_bytes)
    report: dict[str, Any] = {"input_shape": list(image.shape)}
    if settings.scale != 1.0:
        image = cv2.resize(
            image, None, fx=settings.scale, fy=settings.scale, interpolation=cv2.INTER_CUBIC
        )
        report["scaled_to"] = list(image.shape)
    if settings.denoise:
        # fastNlMeansDenoising costs seconds on a 300 dpi page; a 3x3 median
        # removes scanner salt and pepper in milliseconds, which is what a
        # degraded scan actually needs. The heavy filter is kept for small crops.
        if image.size <= SMALL_IMAGE_PIXELS:
            image = cv2.fastNlMeansDenoising(image, h=9)
            report["denoise"] = "nlmeans"
        else:
            image = cv2.medianBlur(image, 3)
            report["denoise"] = "median3"
        report["denoised"] = True
    if settings.deskew:
        angle = _skew_angle(image)
        if MIN_SKEW_DEGREES < abs(angle) <= MAX_SKEW_DEGREES:
            image = _rotate(image, angle)
            report["deskew_degrees"] = round(angle, 3)
        else:
            report["deskew_degrees"] = 0.0
    if settings.binarize:
        image = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        report["binarized"] = True
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise OcrError("the preprocessed image could not be encoded", code="OMNI-EXT-032")
    return encoded.tobytes(), report


def _parse_tsv(tsv: str, *, page: int, scale: float) -> tuple[list[Word], list[dict[str, Any]]]:
    words: list[Word] = []
    lines: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        if row.get("level") != "5":
            continue
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            confidence = float(row.get("conf") or -1)
            left = float(row.get("left") or 0)
            top = float(row.get("top") or 0)
            width = float(row.get("width") or 0)
            height = float(row.get("height") or 0)
        except ValueError:
            continue
        if confidence < 0:
            continue
        box = BBox(left * scale, top * scale, (left + width) * scale, (top + height) * scale)
        words.append(Word(text=text, bbox=box, page=page, confidence=confidence / 100.0))
        lines.append(
            {
                "line": f"{row.get('block_num')}-{row.get('par_num')}-{row.get('line_num')}",
                "confidence": confidence / 100.0,
            }
        )
    return words, lines


def ocr_image(
    image_bytes: bytes,
    *,
    page: int = 0,
    dpi: int = 300,
    lang: str = DEFAULT_LANG,
    psm: int = DEFAULT_PSM,
    preprocess_options: PreprocessOptions | None = None,
) -> tuple[list[Word], dict[str, Any]]:
    """Recognise one rendered page, returning words with confidences."""
    from omni.commercial.guards import require_ocr  # noqa: PLC0415 - see guards

    require_ocr()
    if not TESSERACT:
        raise OcrError(
            "no OCR engine is installed on this machine",
            code="OMNI-EXT-033",
            context={"engine": "tesseract"},
        )
    languages = available_languages()
    requested = [item for item in lang.split("+") if item]
    missing = [item for item in requested if item not in languages]
    if missing:
        raise OcrError(
            "the OCR engine is missing language data",
            code="OMNI-EXT-034",
            context={"missing": missing, "available": list(languages)},
        )
    prepared, preprocessing = preprocess(image_bytes, preprocess_options)
    env = dict(os.environ)
    directory = tessdata_dir()
    if directory is not None:
        env["TESSDATA_PREFIX"] = str(directory)
    with tempfile.TemporaryDirectory(prefix="omni-ocr-") as workdir:
        image_path = Path(workdir) / "page.png"
        image_path.write_bytes(prepared)
        base = Path(workdir) / "out"
        command = [
            TESSERACT,
            str(image_path),
            str(base),
            "-l",
            lang,
            "--psm",
            str(psm),
            "tsv",
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, text=True, env=env, timeout=300, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrError(
                "the OCR engine did not finish in time",
                code="OMNI-EXT-035",
                context={"page": page, "timeout_seconds": 300},
            ) from exc
        if completed.returncode != 0:
            raise OcrError(
                "the OCR engine failed",
                code="OMNI-EXT-036",
                context={
                    "page": page,
                    "returncode": completed.returncode,
                    "stderr": completed.stderr[:200],
                },
            )
        tsv_path = base.with_suffix(".tsv")
        if not tsv_path.exists():
            raise OcrError(
                "the OCR engine produced no word boxes; its tsv config is missing",
                code="OMNI-EXT-037",
                context={"tessdata": str(directory) if directory else "system"},
            )
        tsv = tsv_path.read_text(encoding="utf-8", errors="replace")
    scale = 72.0 / dpi
    words, _lines = _parse_tsv(tsv, page=page, scale=scale)
    statistics = {
        "words": len(words),
        "mean_confidence": round(sum(word.confidence or 0.0 for word in words) / len(words), 4)
        if words
        else 0.0,
        "preprocessing": preprocessing,
        "lang": lang,
        "psm": psm,
        "dpi": dpi,
    }
    return words, statistics


def ocr_pdf_page(
    page: pymupdf.Page,
    number: int,
    *,
    dpi: int = 300,
    lang: str = DEFAULT_LANG,
    psm: int = DEFAULT_PSM,
    preprocess_options: PreprocessOptions | None = None,
) -> tuple[list[Word], dict[str, Any]]:
    """Render one PDF page and recognise it."""
    from omni.commercial.guards import require_ocr  # noqa: PLC0415 - see guards

    require_ocr()
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    image_bytes = pixmap.tobytes("png")
    return ocr_image(
        image_bytes,
        page=number,
        dpi=dpi,
        lang=lang,
        psm=psm,
        preprocess_options=preprocess_options,
    )


@register("ocr_page")
def _ocr_page_task(payload: dict[str, Any]) -> dict[str, Any]:
    """Worker entry point: render one page and recognise it."""
    path = str(payload["path"])
    number = int(payload["page"])
    document = pymupdf.open(path)
    try:
        page = document[number]
        words, statistics = ocr_pdf_page(
            page,
            number,
            dpi=int(payload.get("dpi", 300)),
            lang=str(payload.get("lang", DEFAULT_LANG)),
            psm=int(payload.get("psm", DEFAULT_PSM)),
            preprocess_options=PreprocessOptions(
                deskew=bool(payload.get("deskew", True)),
                denoise=bool(payload.get("denoise", True)),
            ),
        )
    finally:
        document.close()
    return {
        "words": [
            [
                word.text,
                word.bbox.x0,
                word.bbox.y0,
                word.bbox.x1,
                word.bbox.y1,
                word.confidence,
                word.page,
            ]
            for word in words
        ],
        "stats": statistics,
    }


@register("ocr_page_paddle")
def _ocr_page_paddle_task(payload: dict[str, Any]) -> dict[str, Any]:
    """Worker entry point: render one page and recognise it with PaddleOCR."""
    path = str(payload["path"])
    number = int(payload["page"])
    document = pymupdf.open(path)
    try:
        words, statistics = ocr_pdf_page_paddle(
            document[number],
            number,
            dpi=int(payload.get("dpi", 150)),
            lang=str(payload.get("lang", "ara+eng")),
        )
    finally:
        document.close()
    return {
        "words": [
            [
                word.text,
                word.bbox.x0,
                word.bbox.y0,
                word.bbox.x1,
                word.bbox.y1,
                word.confidence,
                word.page,
            ]
            for word in words
        ],
        "stats": statistics,
    }
