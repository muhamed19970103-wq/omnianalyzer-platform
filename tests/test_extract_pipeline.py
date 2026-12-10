"""End-to-end extraction over a small generated corpus.

The corpus is generated here (never customer files) so every field has a label
written by the generator. One session fixture builds the documents and extracts
each of them once; the tests then assert on those results, which keeps the whole
file to a few seconds.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unicodedata
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_pdf import (
    build_form,
    build_invoice_arabic,
    build_invoice_english,
    build_nested_table,
    build_receipt_arabic,
    build_scanned_variant,
    build_statement_english,
    build_unruled_table,
)
from omni.extract import ExtractOptions, extract_document
from omni.extract.ocr import available_languages, engine_info, ocr_pdf_page, preprocess

ARABIC_RANGES = (
    ("\u0600", "\u06ff"),  # Arabic
    ("\u0750", "\u077f"),  # Arabic Supplement
    ("\ufb50", "\ufdff"),  # Arabic Presentation Forms-A
    ("\ufe70", "\ufeff"),  # Arabic Presentation Forms-B: what a shaper writes
)


def has_arabic_text(text: str) -> bool:
    """Whether this text carries Arabic in any form, shaped or not.

    A PDF's text layer holds the shaped presentation forms (U+FE70-U+FEFF), not
    the letters they came from, so a check for U+0600-U+06FF alone says "no
    Arabic" about a page full of it.
    """
    return any(low <= character <= high for character in text for low, high in ARABIC_RANGES)


@pytest.fixture(scope="session")
def corpus(tmp_path_factory) -> dict[str, Path]:
    """Build the small corpus once and return the paths."""
    root = tmp_path_factory.mktemp("phase4-corpus")
    paths = {
        "invoice_ar": root / "invoice_ar.pdf",
        "invoice_en": root / "invoice_en.pdf",
        "receipt_ar": root / "receipt_ar.pdf",
        "statement_en": root / "statement_en.pdf",
        "table_unruled": root / "table_unruled.pdf",
        "table_nested": root / "table_nested.pdf",
        "form_en": root / "form_en.pdf",
    }
    build_invoice_arabic(paths["invoice_ar"])
    build_invoice_english(paths["invoice_en"])
    build_receipt_arabic(paths["receipt_ar"])
    build_statement_english(paths["statement_en"])
    build_unruled_table(paths["table_unruled"])
    build_nested_table(paths["table_nested"])
    build_form(paths["form_en"])
    scan = root / "invoice_en_scan.pdf"
    build_scanned_variant(paths["invoice_en"], scan, dpi=200, noise=8.0)
    paths["invoice_en_scan"] = scan
    # Known limit: a document that carries the words but draws them in a face the
    # extractor cannot decode still reaches the tests and fails there with a
    # KeyError on the field it could not read. This check cannot see that layer -
    # it only proves the document says what the tests look for.
    #
    # A fixture that draws nothing makes every test below it measure the wrong
    # thing. On Windows the Arabic face failed to load, the corpus came out
    # without the words the tests look for, and the failures read like product
    # defects (`KeyError: items_sum_to_subtotal` on a document that never had the
    # items). Each document is checked for the text the tests below assert on,
    # before any of them runs.
    required = {
        # Every string here was read off the built document, not guessed from the
        # test below: the invoice's totals are printed in Arabic-Indic digits and
        # the computed ones are not printed at all.
        "invoice_ar": {"20260042", "200.00", "120.00", "40.00"},
        "invoice_en": {"INV-2026-0042", "360.00", "50.40", "410.40"},
        "receipt_ar": {"120.00", "45.50", "80.00", "245.50"},
        "statement_en": {"100200300400", "8029.50"},
        "table_unruled": {"Region", "Units", "Revenue", "Cairo", "Giza", "Alex"},
        "table_nested": {"Month", "Value", "Jan", "Feb"},
        "form_en": {"INV-777", "410.40"},
    }
    for name, wanted in required.items():
        text = " ".join(word[4] for word in pymupdf.open(str(paths[name]))[0].get_text("words"))
        missing = {value for value in wanted if value not in text}
        assert not missing, (
            f"the fixture's {name} does not contain {sorted(missing)}; this is the "
            f"document, not the product (text on the page: {text[:160]!r})"
        )
    for name in ("invoice_ar", "receipt_ar"):
        text = " ".join(word[4] for word in pymupdf.open(str(paths[name]))[0].get_text("words"))
        assert has_arabic_text(text), (
            f"the fixture drew no Arabic into {name}: {text[:120]!r} - the face did "
            "not load, so every assertion about Arabic fields below is about a "
            "document that does not contain them"
        )
    return paths


@pytest.fixture(scope="session")
def digital(corpus: dict[str, Path]) -> dict[str, object]:
    """Every digital document, extracted once with tables on and OCR off."""
    return {
        name: extract_document(path, ExtractOptions(ocr=False))
        for name, path in corpus.items()
        if name != "invoice_en_scan"
    }


def _fields(result) -> dict[str, str]:
    return {value.field: value.value for value in result.report.fields if value.value is not None}


def test_arabic_invoice_fields(digital) -> None:
    """The Arabic digital invoice reads all seven fields and closes its arithmetic."""
    fields = _fields(digital["invoice_ar"])
    assert fields["invoice_number"] == "20260042"
    assert fields["date"] == "2026-01-02"
    assert fields["subtotal"] == "360.00"
    assert fields["tax"] == "50.40"
    assert fields["total"] == "410.40"
    checks = {check["check"]: check["passed"] for check in digital["invoice_ar"].report.arithmetic}
    assert checks["items_sum_to_subtotal"] is True
    assert checks["subtotal_plus_tax_equals_total"] is True


def test_english_invoice_fields(digital) -> None:
    """The English digital invoice reads its vendor and customer by name."""
    fields = _fields(digital["invoice_en"])
    assert fields["vendor"].lower().startswith("nile")
    assert fields["customer"].lower().startswith("cairo")
    assert fields["total"] == "410.40"


def test_receipt_fields(digital) -> None:
    """A receipt carries merchant, date and total, and no invoice number."""
    fields = _fields(digital["receipt_ar"])
    assert fields["date"] == "2026-02-11"
    assert fields["total"] == "245.50"
    assert "invoice_number" not in fields


def test_statement_stitches_two_pages(digital) -> None:
    """The statement table is stitched across both pages and balances."""
    report = digital["statement_en"].report
    assert report.pages == 2
    assert _fields(digital["statement_en"])["closing_balance"] == "8029.50"
    assert report.tables, "the statement table must be detected"
    checks = {check["check"]: check["passed"] for check in report.arithmetic}
    assert any(name.endswith("closing_balance") or "closing" in name for name in checks)


def test_form_values_come_from_the_acroform(digital) -> None:
    """A filled form field outranks anything read from the text layer."""
    report = digital["form_en"].report
    assert report.form_fields
    by_name = {value.field: value for value in report.fields}
    assert by_name["invoice_number"].value == "INV-777"
    assert by_name["invoice_number"].method == "form-field"
    assert by_name["invoice_number"].confidence >= 0.99


def test_unruled_table_is_detected_without_rules(digital, corpus) -> None:
    """A table with no ruling lines is still found by word alignment.

    Three layers can produce an empty result here and they need different fixes:
    the document may not carry the words at all, the finder may see no table, or
    the table may be found and then dropped. The old assertion was `assert tables`
    and said none of that - on Windows it failed as `assert ()` with nothing to go
    on. Each layer is now checked in order, and the failure names the one that
    broke.
    """
    path = corpus["table_unruled"]
    document = pymupdf.open(str(path))
    page = document[0]
    # The platform report. A failure here has to say which platform saw what, or
    # the next round is another guess: the PyMuPDF build decides how tables are
    # found, the page's own text decides whether there was anything to find, and
    # the file itself is what the report is about.
    copy = Path(tempfile.gettempdir()) / "omni-table-unruled.pdf"
    copy.write_bytes(path.read_bytes())
    # Kept for the failure message below instead of printed on every run: the
    # platform report only has to exist when something goes wrong.
    platform_report = (
        f"platform {sys.platform} python {sys.version.split()[0]}, "
        f"pymupdf {getattr(pymupdf, 'version', ('?',))}, "
        f"mupdf {getattr(pymupdf, 'mupdf_version', '?')}, "
        f"document {copy} ({copy.stat().st_size} bytes), "
        f"first 300 characters of the page text {page.get_text()[:300]!r}"
    )
    words = {word[4] for word in page.get_text("words")}
    expected = {"Region", "Units", "Revenue", "Cairo", "Giza", "Alex"}
    missing = expected - words
    assert not missing, (
        f"the fixture's PDF does not contain {sorted(missing)}; this is the document, "
        f"not the detector (words on the page: {sorted(words)[:20]}); {platform_report}"
    )
    found = document[0].find_tables()
    raw = [
        (
            len([row for row in table.extract() if row]),
            max((len(row) for row in table.extract() if row), default=0),
        )
        for table in getattr(found, "tables", [])
    ]
    tables = digital["table_unruled"].report.tables
    assert tables, (
        f"the words are on the page and the finder returned {raw or 'no tables'}; "
        "the table was lost between the finder and the report"
    )
    assert tables[0].ruled is False, f"a table with no rules reported ruled=True: {tables[0]}"
    assert len(tables[0].cells) >= 3, (
        f"the table was found with {len(tables[0].cells)} rows and {tables[0].columns} columns"
    )


def test_nested_table_is_detected(digital) -> None:
    """The nested table is found; nesting is not yet split into two grids."""
    tables = digital["table_nested"].report.tables
    assert tables
    assert len(tables[0].cells) >= 3


def test_report_serialises_without_words(digital) -> None:
    """The report serialises to plain JSON-able data."""
    payload = digital["invoice_ar"].to_dict()
    assert payload["report"]["source_sha256"]
    assert payload["report"]["pages"] == 1
    assert payload["report"]["fields"][0]["field"]


def test_source_hash_is_stable(digital, corpus) -> None:
    """The recorded hash is the hash of the file on disk."""
    import hashlib

    digest = hashlib.sha256(corpus["invoice_ar"].read_bytes()).hexdigest()
    assert digital["invoice_ar"].report.source_sha256 == digest


@pytest.mark.skipif("ara" not in available_languages(), reason="Arabic tesseract data is absent")
def test_scanned_english_invoice_reads_through_ocr(corpus) -> None:
    """A clean scan of the English invoice is read by the OCR path."""
    result = extract_document(corpus["invoice_en_scan"], ExtractOptions(ocr=True, isolate=False))
    assert result.report.ocr_pages == 1
    assert result.report.ocr_engine == "tesseract"
    fields = _fields(result)
    assert fields.get("total") == "410.40"


def test_engine_info_reports_what_is_installed() -> None:
    """The engine report names the binary, the languages and the paddle flag."""
    info = engine_info()
    assert info["engine"] in {"tesseract", "none"}
    assert isinstance(info["languages"], list)
    assert isinstance(info["paddle"], bool)


def test_preprocess_reports_what_it_did() -> None:
    """Preprocessing returns an image and a record of every step."""
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 100), "Total: 410.40", fontsize=14)
    pixmap = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    image, report = preprocess(pixmap.tobytes("png"))
    document.close()
    assert image[:4] == b"\x89PNG"
    assert report["input_shape"]
    assert "denoise" in report


def test_the_invoice_items_are_found_with_the_face_the_build_ships(tmp_path: Path) -> None:
    """الفاتورة المرسومة بخط البرنامج العربي لازم تطلع نفس الحقول ونفس الجدول.

    الفاتورة العربية في الـcorpus مرسومة بـDejaVu Sans (خط النظام). النسخة اللي
    بتتسلّم بتحمل IBM Plex Sans Arabic للعربي، فلازم نفس الفاتورة بالخط ده تطلع
    نفس الحقول وتقفل نفس الحساب. الخط بيتسجّل باسمه الخاص وبيتبعت للبيلدر
    بالاسم: تسجيل اسم متسجّل قبل كده مش بيستبدله، فالاختبار القديم كان بيرسم
    بـDejaVu وهو فاكر إنه بيرسم بـPlex.
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    import corpus_pdf

    shipped = str(corpus_pdf.FONT_DIR / "IBMPlexSansArabic-Regular.ttf")
    pdfmetrics.registerFont(TTFont("ShippedArabic", shipped))
    path = tmp_path / "invoice_ar_shipped.pdf"
    build_invoice_arabic(path, latin_font="ShippedArabic")

    result = extract_document(path, ExtractOptions(ocr=False))
    fields = _fields(result)
    assert fields["total"] == "410.40"
    assert fields["subtotal"] == "360.00"
    checks = {check["check"]: check["passed"] for check in result.report.arithmetic}
    assert checks["items_sum_to_subtotal"] is True


def test_a_ruled_grid_keeps_the_columns_the_rules_draw(tmp_path: Path) -> None:
    """الجدول المسطّر لازم يحافظ على أعمدته حتى لو عمود منه من غير نص.

    لو الخط مفيهوش الحروف العربية، خلايا العمود بتتطلع فاضية من الملف نفسه.
    كاشف PyMuPDF بيقرا الشبكة من النص اللي شايفه، فبيرجّع ٣×٣ ويضيّع العمود
    الرابع (البيان) وصف العنوان، رغم إن الخطوط المرسومة ٤×٤. القاعدة: الخطوط
    المرسومة هي اللي بتحدد الشبكة، والنص بيتملا جواها.
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    import corpus_pdf

    latin = str(corpus_pdf.FONT_DIR / "IBMPlexSans-Regular.ttf")
    pdfmetrics.registerFont(TTFont("ShippedLatin", latin))
    path = tmp_path / "invoice_ar_latin_face.pdf"
    build_invoice_arabic(path, latin_font="ShippedLatin")

    result = extract_document(path, ExtractOptions(ocr=False))
    assert len(result.report.tables) == 1
    table = result.report.tables[0]
    assert table.ruled is True
    assert (table.rows, table.columns) == (4, 4)
    # the three numeric columns still read, in the order the rules put them
    assert [row[0] for row in table.cells[1:]] == ["200.00", "120.00", "40.00"]
    assert [row[2] for row in table.cells[1:]] == ["2", "1", "4"]


ARABIC_SOURCE = (
    Path(__file__).resolve().parent.parent
    / "docs"
    / "sources"
    / "eg-income-tax-law-151-2026-ar.pdf"
)
EASTERN_TO_ASCII = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _numbers(text: str) -> set[str]:
    """Every number in a page, with Eastern-Arabic digits folded to ASCII."""
    folded = unicodedata.normalize("NFKC", text).translate(EASTERN_TO_ASCII)
    return set(re.findall(r"\d+", folded))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "measured 2026-12-10 on docs/sources/eg-income-tax-law-151-2026-ar.pdf page 4: "
        "tesseract ara+eng at 300 dpi reads 2 of 12 numbers (0.167) and ara_best reads the "
        "same, so the numerals are not a model problem; PaddleOCR 3 of 12 at 150 dpi and "
        "2 of 12 at 200 dpi. Tracked as DF-08 in docs/OPEN-DEFECTS.md. Remove this marker once the numbers are read back."
    ),
)
def test_arabic_page_numbers_read_back() -> None:
    """Numbers on a real Arabic page survive OCR, not just the words around them."""
    document = pymupdf.open(ARABIC_SOURCE)
    page = document[3]
    truth = _numbers(page.get_text("text"))
    assert truth, "the source page carries no numbers to compare against"
    words, report = ocr_pdf_page(page, 4, dpi=300, lang="ara+eng")
    read = _numbers(" ".join(word.text for word in words))
    recall = len(truth & read) / len(truth)
    assert recall >= 0.8, (
        f"OCR read {len(truth & read)} of {len(truth)} numbers ({recall:.3f}) on page 4; "
        f"missing {sorted(truth - read)}; engine={report.get('engine')}"
    )


def test_paddle_results_arriving_as_numpy_arrays_are_read(monkeypatch) -> None:
    """PaddleOCR hands back numpy arrays; reading them must not raise."""
    import numpy as np

    from omni.extract import ocr as ocr_module

    class StubEngine:
        """The shape PaddleOCR 3.x actually returns: arrays, not lists."""

        def predict(self, _image: object) -> list[dict[str, object]]:
            return [
                {
                    "rec_texts": ["العدد ٦٢٠٢", "٥٢"],
                    "rec_scores": np.array([0.97, 0.91], dtype="float32"),
                    "rec_boxes": np.array([[10, 20, 200, 40], [10, 50, 90, 70]], dtype="int32"),
                }
            ]

    page = pymupdf.open().new_page()
    page.insert_text((72, 100), "x", fontsize=12)
    image = page.get_pixmap(dpi=100, colorspace=pymupdf.csGRAY).tobytes("png")

    monkeypatch.setattr(ocr_module, "paddle_available", lambda: True)
    monkeypatch.setattr(ocr_module, "_paddle_engine", lambda _lang: StubEngine())

    words, statistics = ocr_module.ocr_image_paddle(image, page=1, dpi=150, lang="ara")

    assert [word.text for word in words] == ["العدد ٦٢٠٢", "٥٢"]
    assert statistics["words"] == 2
    assert words[0].confidence == pytest.approx(0.97, abs=0.01)
    # 150 dpi means 72/150 pt per pixel: the box is scaled back to points.
    assert words[0].bbox.y0 == pytest.approx(20 * 72 / 150, abs=0.01)
