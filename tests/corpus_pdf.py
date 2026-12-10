"""Generating the labelled extraction corpus.

Every file here is generated, not collected: there are no customer documents on
the build box. Each document is written together with the values it is supposed
to contain, so precision and recall can be measured instead of estimated.

Arabic label lines are drawn through PyMuPDF's HTML engine, which shapes and
orders them the way a real Arabic document is shaped. Arabic-Indic amounts are
written on purpose: many generators emit those digits reversed, and the extractor
has to notice rather than trust.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import arabic_reshaper
import cv2
import numpy as np
import pymupdf
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

#: The faces the product itself ships, and a first choice that is not a fact
#: about one Linux box. A single hardcoded system path was the defect: it does
#: not exist on Windows, and the fixture that draws the corpus died with
#: FileNotFoundError before a single document was generated.
FONT_DIR = Path(__file__).resolve().parents[1] / "src" / "omni" / "ui" / "fonts"

#: The Latin face, best first. Where DejaVu is absent - Windows - the bundled
#: IBM Plex Sans is used, so the same fixture draws with a different face there.
#:
#: A correction, measured: an earlier note here said the invoice's table was
#: "recognised with DejaVu's metrics and not with IBM Plex Sans's", and called it
#: font-metric sensitivity in the extractor. That was wrong. `pdftotext` on the
#: two files shows the Plex one has no Arabic in the table at all: drawing Arabic
#: through a Latin-only face drops the text from the document, so the extractor
#: was reading a table whose labels were never written. On Windows that cost a
#: real test failure (`test_arabic_invoice_fields`: KeyError
#: 'items_sum_to_subtotal'). The face is now chosen by content, below, so the
#: corpus is the same document on every platform.
LATIN_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    str(FONT_DIR / "IBMPlexSans-Regular.ttf"),
)
ARABIC_FONT_PATH = str(FONT_DIR / "IBMPlexSansArabic-Regular.ttf")
#: The name the Arabic face is registered under. It is the face the product ships,
#: so a document drawn here looks the same on Windows and on Linux.
ARABIC_FONT_NAME = "NotoArabic"
LATIN_FONT_PATH = next(
    (path for path in LATIN_CANDIDATES if Path(path).is_file()), LATIN_CANDIDATES[-1]
)


#: MuPDF reads the CSS as text, so a Windows path's backslashes are escape
#: sequences there: "\a" is a character, not a separator, and Windows measured
#: "cannot locate font 'D:aomnianalyzer-platform...'" with the Arabic missing
#: from the page. A quoted URL with forward slashes is the CSS spelling and the
#: same string on every platform.
def css_url(path: str) -> str:
    return '"' + Path(path).as_posix() + '"'


ARABIC_CSS = f"@font-face {{font-family: ar; src: url({css_url(ARABIC_FONT_PATH)});}}"

ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"

INVOICE_ITEMS = (
    ("ورق تصوير", "2", "100.00", "200.00"),
    ("حبر طابعة", "1", "120.00", "120.00"),
    ("دباسات", "4", "10.00", "40.00"),
)
SUBTOTAL = "360.00"
TAX = "50.40"
TOTAL = "410.40"

STATEMENT_ROWS = (
    ("2026-01-03", "Office supplies", "150.00", "", "4850.00"),
    ("2026-01-07", "Incoming transfer", "", "2000.00", "6850.00"),
    ("2026-01-11", "Electricity bill", "320.50", "", "6529.50"),
    ("2026-01-19", "Client deposit", "", "1500.00", "8029.50"),
)
OPENING = "5000.00"
CLOSING = "8029.50"


def _register_fonts() -> None:
    if ARABIC_FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(ARABIC_FONT_NAME, ARABIC_FONT_PATH))
    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", LATIN_FONT_PATH))


def shaped(text: str) -> str:
    """Shape Arabic and apply the bidi algorithm, as a print engine would."""
    return get_display(arabic_reshaper.reshape(text))


def arabic_number(value: str) -> str:
    """Render ASCII digits as Arabic-Indic digits, keeping separators."""
    return "".join(ARABIC_DIGITS[int(char)] if char.isdigit() else char for char in value)


def has_arabic(text: str) -> bool:
    """Whether this text needs a face that can draw Arabic."""
    return any("\u0600" <= character <= "\u06ff" for character in text)


def face_for(rows: list[list[str]], latin: str) -> str:
    """The face a table is drawn with, chosen by what the table says.

    Arabic through a Latin-only face is not a font substitution: reportlab writes
    no glyph and no text, and the labels vanish from the PDF. The corpus then
    measures a document that does not contain the words it claims to, differently
    on every platform depending on which Latin face was found. Arabic cells are
    therefore drawn with the bundled Arabic face, and Latin-only tables keep the
    Latin face.
    """
    if any(has_arabic(cell) for row in rows for cell in row):
        return ARABIC_FONT_NAME
    return latin


def _table(
    rows: list[list[str]],
    *,
    widths: list[float] | None = None,
    ruled: bool = True,
    font: str = "DejaVu",
) -> Table:
    font = face_for(rows, font)
    table = Table(rows, colWidths=widths, hAlign="RIGHT")
    style = [
        ("FONT", (0, 0), (-1, -1), font, 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    ]
    if ruled:
        style.append(("GRID", (0, 0), (-1, -1), 0.6, colors.black))
    else:
        style.append(("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black))
    table.setStyle(TableStyle(style))
    return table


def _draw(sheet: canvas.Canvas, flowable: Table, x: float, y: float) -> None:
    _width, height = flowable.wrapOn(sheet, 500, 700)
    flowable.drawOn(sheet, x, y - height)


def _html_lines(path: Path, rect: tuple[float, float, float, float], html: str) -> None:
    """Draw Arabic lines through PyMuPDF's HTML engine, which shapes and orders them."""
    document = pymupdf.open(str(path))
    page = document[0]
    page.insert_htmlbox(pymupdf.Rect(*rect), html, css=ARABIC_CSS)
    document.saveIncr()
    document.close()


def build_invoice_arabic(path: Path, *, latin_font: str = "DejaVu") -> dict[str, Any]:
    """An Arabic RTL invoice: shaped label lines plus a ruled items table.

    ``latin_font`` names the registered face the table is drawn with. A caller
    that wants the face the build ships registers it under its own name and
    passes that name: re-registering an existing name does not replace it, so
    renaming a font the module already registered would draw the old face.
    """
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    rows = [["القيمة", "سعر الوحدة", "الكمية", "البيان"]]
    for description, quantity, price, amount in INVOICE_ITEMS:
        rows.append([amount, price, quantity, shaped(description)])
    _draw(sheet, _table(rows, widths=[90, 90, 60, 180], font=latin_font), 40, height - 250)
    sheet.showPage()
    sheet.save()
    _html_lines(
        path,
        (40, 40, 555, 250),
        """<div style="font-family: ar; font-size:13px; direction:rtl; text-align:right">
<b style="font-size:19px">فاتورة ضريبية</b><br/>
رقم الفاتورة: <span style="white-space:nowrap">20260042</span><br/>
التاريخ: <span style="white-space:nowrap">2026/01/02</span><br/>
اسم الشركة: نور للتوريدات<br/>
اسم العميل: مؤسسة النيل
</div>""",
    )
    _html_lines(
        path,
        (40, 560, 555, 700),
        f"""<div style="font-family: ar; font-size:13px; direction:rtl; text-align:right">
المجموع الفرعي: <span style="white-space:nowrap">{arabic_number(SUBTOTAL)}</span><br/>
ضريبة القيمة المضافة: <span style="white-space:nowrap">{arabic_number(TAX)}</span><br/>
<b>الإجمالي: <span style="white-space:nowrap">{arabic_number(TOTAL)}</span></b>
</div>""",
    )
    return {
        "kind": "invoice",
        "fields": {
            "invoice_number": "20260042",
            "date": "2026-01-02",
            "subtotal": SUBTOTAL,
            "tax": TAX,
            "total": TOTAL,
        },
        "items": len(INVOICE_ITEMS),
    }


def build_invoice_english(path: Path) -> dict[str, Any]:
    """An English invoice with a ruled table and consistent arithmetic."""
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    sheet.setFont("DejaVu", 18)
    sheet.drawString(50, height - 60, "TAX INVOICE")
    sheet.setFont("DejaVu", 11)
    sheet.drawString(50, height - 95, "Invoice No: INV-2026-0042")
    sheet.drawString(50, height - 115, "Date: 2026-01-02")
    sheet.drawString(50, height - 135, "Vendor: Nile Supplies Co")
    sheet.drawString(50, height - 155, "Customer: Cairo Traders")
    rows = [["Description", "Qty", "Unit Price", "Amount"]]
    for description, quantity, price, amount in (
        ("Paper", "2", "100.00", "200.00"),
        ("Toner", "1", "120.00", "120.00"),
        ("Stapler", "4", "10.00", "40.00"),
    ):
        rows.append([description, quantity, price, amount])
    _draw(sheet, _table(rows, widths=[200, 50, 80, 90]), 50, height - 180)
    sheet.setFont("DejaVu", 11)
    sheet.drawString(50, height - 400, "Subtotal: 360.00")
    sheet.drawString(50, height - 420, "VAT 14%: 50.40")
    sheet.setFont("DejaVu", 13)
    sheet.drawString(50, height - 445, "Total: 410.40")
    sheet.showPage()
    sheet.save()
    return {
        "kind": "invoice",
        "fields": {
            "invoice_number": "20260042",
            "date": "2026-01-02",
            "subtotal": SUBTOTAL,
            "tax": TAX,
            "total": TOTAL,
        },
        "items": 3,
    }


def build_receipt_arabic(path: Path) -> dict[str, Any]:
    """A small Arabic receipt: merchant, date, three items, one total."""
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=(300, 500))
    rows = [["القيمة", "الصنف"]]
    for description, amount in (("أرز", "120.00"), ("سكر", "45.50"), ("زيت", "80.00")):
        rows.append([amount, shaped(description)])
    _draw(sheet, _table(rows, widths=[80, 140]), 30, 330)
    sheet.showPage()
    sheet.save()
    _html_lines(
        path,
        (10, 20, 290, 150),
        """<div style="font-family: ar; font-size:11px; direction:rtl; text-align:right">
<b style="font-size:14px">إيصال بيع</b><br/>
اسم المتجر: بقالة الأمانة<br/>
التاريخ: <span style="white-space:nowrap">2026/02/11</span>
</div>""",
    )
    _html_lines(
        path,
        (10, 380, 290, 470),
        """<div style="font-family: ar; font-size:13px; direction:rtl; text-align:right">
<b>الإجمالي: <span style="white-space:nowrap">245.50</span></b>
</div>""",
    )
    return {
        "kind": "receipt",
        "fields": {"merchant": "بقالة الأمانة", "date": "2026-02-11", "total": "245.50"},
        "items": 3,
    }


def build_statement_english(path: Path, *, pages: int = 2) -> dict[str, Any]:
    """A bank statement whose header repeats on every page and whose balance runs."""
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    for page_index in range(pages):
        sheet.setFont("DejaVu", 15)
        sheet.drawString(50, height - 55, "ACCOUNT STATEMENT")
        sheet.setFont("DejaVu", 10)
        sheet.drawString(50, height - 80, "Account No: 100200300400")
        sheet.drawString(50, height - 98, "Opening Balance: 5000.00")
        rows = [["Date", "Description", "Debit", "Credit", "Balance"]]
        for date, description, debit, credit, balance in STATEMENT_ROWS[
            page_index * 2 : page_index * 2 + 2
        ]:
            rows.append([date, description, debit, credit, balance])
        _draw(sheet, _table(rows, widths=[70, 180, 70, 70, 80]), 50, height - 120)
        sheet.drawString(50, height - 320, f"Closing Balance: {CLOSING}")
        sheet.drawString(50, 40, f"Page {page_index + 1} of {pages}")
        sheet.showPage()
    sheet.save()
    return {
        "kind": "bank_statement",
        "fields": {
            "account": "100200300400",
            "opening_balance": OPENING,
            "closing_balance": CLOSING,
        },
        "rows": len(STATEMENT_ROWS),
    }


def build_unruled_table(path: Path) -> dict[str, Any]:
    """A table with no rules at all: alignment is the only signal."""
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    sheet.setFont("DejaVu", 10)
    header = ["Region", "Units", "Revenue"]
    rows = [["Cairo", "120", "14400.00"], ["Giza", "80", "9600.00"], ["Alex", "45", "5400.00"]]
    columns = [50, 200, 300]
    for index, name in enumerate(header):
        sheet.drawString(columns[index], height - 100, name)
    for row_index, row in enumerate(rows, start=1):
        for column_index, cell in enumerate(row):
            sheet.drawString(columns[column_index], height - 100 - row_index * 18, cell)
    sheet.showPage()
    sheet.save()
    return {"kind": "table", "header": header, "rows": len(rows)}


def build_nested_table(path: Path) -> dict[str, Any]:
    """A small table drawn inside a larger one."""
    _register_fonts()
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    outer = [["Category", "Detail"], ["North", "see below"], ["South", "see below"]]
    _draw(sheet, _table(outer, widths=[150, 150]), 60, height - 120)
    inner = [["Month", "Value"], ["Jan", "120.00"], ["Feb", "130.00"]]
    _draw(sheet, _table(inner, widths=[80, 80]), 230, height - 180)
    sheet.showPage()
    sheet.save()
    return {"kind": "table", "nested": True, "inner_rows": 3}


def build_form(path: Path) -> dict[str, Any]:
    """A real AcroForm with three text fields."""
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((60, 80), "INVOICE FORM", fontsize=16)
    for name, label, y in (
        ("invoice_no", "Invoice No", 120),
        ("total", "Total", 160),
        ("date", "Date", 200),
    ):
        page.insert_text((60, y), f"{label}:", fontsize=11)
        widget = pymupdf.Widget()
        widget.field_name = name
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.rect = pymupdf.Rect(180, y - 12, 400, y + 4)
        widget.field_value = {
            "invoice_no": "INV-777",
            "total": "410.40",
            "date": "2026-01-02",
        }[name]
        page.add_widget(widget)
    document.save(str(path))
    document.close()
    return {
        "kind": "invoice",
        "fields": {"invoice_no": "INV-777", "total": "410.40", "date": "2026-01-02"},
    }


def _render_first_page(source: Path, dpi: int) -> np.ndarray:
    document = pymupdf.open(str(source))
    pixmap = document[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    document.close()
    buffer = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    return buffer.copy()


def build_scanned_variant(
    source: Path,
    target: Path,
    *,
    dpi: int = 300,
    rotation: float = 0.0,
    noise: float = 0.0,
    blur: int = 0,
    jpeg_quality: int | None = None,
) -> None:
    """Degrade a digital page into an image-only PDF, the way a scanner would."""
    image = _render_first_page(source, dpi)
    if blur > 1:
        image = cv2.GaussianBlur(image, (blur, blur), 0)
    if rotation:
        height, width = image.shape[:2]
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), rotation, 1.0)
        image = cv2.warpAffine(
            image, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )
    if noise > 0:
        generator = np.random.default_rng(seed=int(rotation * 100) + dpi)
        image = np.clip(
            image.astype(np.float32) + generator.normal(0, noise, image.shape), 0, 255
        ).astype(np.uint8)
    if jpeg_quality is not None:
        ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
        if not ok:
            raise RuntimeError("jpeg encode failed")
        image = cv2.imdecode(encoded, cv2.IMREAD_GRAYSCALE)
    output = pymupdf.open()
    page = output.new_page(width=595, height=842)
    ok, png = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("png encode failed")
    page.insert_image(page.rect, stream=png.tobytes())
    output.save(str(target))
    output.close()


def build_corpus(root: Path) -> dict[str, dict[str, Any]]:
    """Write every document and return the ground truth keyed by name."""
    root.mkdir(parents=True, exist_ok=True)
    corpus: dict[str, dict[str, Any]] = {}
    builders = {
        "invoice_ar": build_invoice_arabic,
        "invoice_en": build_invoice_english,
        "receipt_ar": build_receipt_arabic,
        "statement_en": build_statement_english,
        "table_unruled": build_unruled_table,
        "table_nested": build_nested_table,
        "form_en": build_form,
    }
    for name, builder in builders.items():
        path = root / f"{name}.pdf"
        truth = builder(path)
        corpus[name] = {"path": path, "truth": truth}

    variants = (
        ("invoice_ar", "invoice_ar_scan_clean", {"dpi": 300, "jpeg_quality": 95}),
        (
            "invoice_en",
            "invoice_en_scan_degraded",
            {"dpi": 200, "rotation": 2.5, "noise": 18.0, "blur": 3, "jpeg_quality": 70},
        ),
        (
            "invoice_en",
            "invoice_en_scan_bad",
            {"dpi": 120, "rotation": 5.0, "noise": 35.0, "blur": 5, "jpeg_quality": 45},
        ),
        ("receipt_ar", "receipt_ar_scan", {"dpi": 300, "rotation": 1.5, "noise": 10.0}),
    )
    for source_name, target_name, settings in variants:
        target = root / f"{target_name}.pdf"
        build_scanned_variant(corpus[source_name]["path"], target, **settings)
        corpus[target_name] = {"path": target, "truth": corpus[source_name]["truth"]}
    return corpus
