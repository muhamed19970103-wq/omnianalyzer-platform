"""HTML output that is right-to-left correct, with every number linked to its source.

Arabic runs in an RTL document; Latin numbers and units are isolated in an LTR
span so a figure such as 3.785412 does not get its decimal point or its minus
sign reordered by the bidi algorithm. Every number carries a link to the page
of the saved source it was read from.

The document is one file a reader can move or mail: a chart is written into it
as a data URI, not as a link to a path on the machine that built it.
"""

from __future__ import annotations

import base64
import mimetypes
from collections.abc import Mapping
from decimal import Decimal
from html import escape
from pathlib import Path
from typing import Any, Final

from omni.branding.money import is_money
from omni.reporting import design
from omni.reporting.model import (
    Figure,
    FormulaCell,
    NumberCell,
    Paragraph,
    Report,
    ReportError,
    Table,
    column_letter,
)
from omni.reporting.numbers import money_column_places, report_number

__all__ = ["stylesheet", "to_html", "write_html"]


def stylesheet() -> str:
    """The report's CSS, every length and colour a named token from the design."""
    return f"""
body {{ font-family: {design.family()};
       margin: {design.space("6")}px;
       line-height: {design.line_height("normal")};
       color: {design.colour("--text")}; }}
h1 {{ font-size: {design.size_px("title")}px;
     font-weight: {design.weight("bold")}; }}
h2 {{ font-size: {design.size_px("md")}px;
     margin-top: {design.space("6")}px;
     border-bottom: {design.space("px")}px solid {design.colour("--line")}; }}
table {{ border-collapse: collapse;
        width: 100%;
        margin: {design.space("3")}px 0; }}
th, td {{ border: {design.space("px")}px solid {design.colour("--line2")};
         padding: {design.space("1")}px {design.space("1_5")}px;
         text-align: start; }}
th {{ background: {design.colour("--hdr")};
     font-weight: {design.weight("semibold")}; }}
td.num, th.num {{ text-align: end; }}
.num {{ font-variant-numeric: tabular-nums; }}
.formula {{ font-family: Consolas, monospace; }}
a.src {{ font-size: {design.size_px("xs")}px;
        margin-inline-start: {design.space("0_5")}px;
        color: {design.colour("--blue")}; }}
h2.new-page {{ break-before: page; }}
p.approval-flag {{ margin: {design.space("2")}px 0 {design.space("3")}px;
                    padding: {design.space("1_5")}px {design.space("2")}px;
                    border: {design.space("px")}px solid {design.colour("--warn")};
                    font-size: {design.size_px("xs")}px;
                    font-weight: {design.weight("semibold")}; }}
figure {{ margin: {design.space("3")}px 0;
         padding: {design.space("1_5")}px;
         border: {design.space("px")}px dashed {design.colour("--line")}; }}
figure img {{ width: 100%; height: auto; display: block; }}
"""


#: الوحدات اللي الرقم جنبها فلوس: خانتان عشريتان زي باقي البرنامج.
#: كلمات في اسم العمود بتقول إن الرقم فلوس، حتى لو الخانة ملهاش وحدة.
_MONEY_WORDS: Final[tuple[str, ...]] = (
    "مبلغ",
    "مبالغ",
    "سعر",
    "قيمة",
    "إجمالي",
    "اجمالي",
    "تكلفة",
    "رصيد",
    "مدين",
    "دائن",
    "صافي",
    "خصم",
    "ضريبة",
    "amount",
    "price",
    "total",
    "cost",
    "debit",
    "credit",
    "balance",
    "vat",
    "tax",
)

MONEY_UNITS: Final[frozenset[str]] = frozenset(
    {
        "جنيه",
        "ريال",
        "دولار",
        "درهم",
        "دينار",
        "يورو",
        "ج.م",
        "ر.س",
        "EGP",
        "SAR",
        "USD",
        "AED",
        "EUR",
    }
)


def _is_money(unit: str, column: str = "") -> bool:
    """الرقم فلوس؟ القاعدة في `omni.branding.money`، وده الاسم القديم."""
    return is_money(unit, column)


def _number_text(value: Any, unit: str = "", column: str = "", *, places: int | None = None) -> str:
    """رقم في التقرير: فاصلة آلاف دايماً، والدقة على حسب الوحدة.

    الفلوس بخانتين، وأي وحدة تانية بدقتها (لحد ست خانات) مع حذف الأصفار
    الزايدة من الآخر: 0.003785412 تظهر 0.003785، مش 0.00.

    ``places`` هي خانات العمود كله، وبتتحدد قبل رسم الصفوف: نفس الجدول في Word
    بيطلع ``1,250,000.00`` و``1,249,875.50``، وHTML كان بيطلع ``1,250,000``
    جنب ``1,249,875.50`` و``0``، لأن كل خلية كانت بتتنسّق لوحدها.
    """
    return report_number(value, unit, column, places=places)


def _source_name(ref: object) -> str:
    """اسم المصدر اللي القارئ يشوفه: العنوان، والـid لو مفيش عنوان."""
    return getattr(ref, "title", "") or getattr(ref, "source_id", "")


def _number_cell(cell: NumberCell, lang: str, places: int | None = None) -> str:
    """One figure: the value in an LTR island, the unit, and the source link."""
    label = cell.label_ar if lang == "ar" else cell.label_en
    unit = f' <span class="unit" dir="ltr">{escape(cell.unit)}</span>' if cell.unit else ""
    return (
        f'<td class="num" title="{escape(label)}">'
        f'<span class="num" dir="ltr">'
        f"{escape(_number_text(cell.value, cell.unit, cell.note_ar, places=places))}</span>{unit}"
        f'<a class="src" href="{escape(cell.ref.href())}">[{escape(_source_name(cell.ref))}]</a>'
        "</td>"
    )


def _formula_cell(
    cell: FormulaCell,
    lang: str,
    addresses: dict[str, str],
    values: Mapping[str, Decimal],
    places: int | None = None,
) -> tuple[str, str]:
    """One derived figure: what it comes to, and the rule as a note under the table.

    The page shows the number a reader can check against the workbook; the rule
    over the cells it names goes in the note, the same way the Word export does
    it. ``=A2 + A3`` printed where a client expects a figure reads as a machine's
    leftover.
    """
    label = cell.label_ar if lang == "ar" else cell.label_en
    expression = cell.expression
    for name in cell.dependencies:
        if name not in addresses:
            raise ReportError(f"{cell.label_ar}: dependency {name!r} is not in the rows above it")
        expression = expression.replace("{" + name + "}", addresses[name])
    value = cell.value_from(values)
    note = f"{label} = {expression}"
    html = (
        f'<td class="num" title="{escape(label)}">'
        f'<span class="num" dir="ltr">'
        f"{escape(_number_text(value, cell.unit, cell.note_ar, places=places))}</span>"
        f'<a class="src" href="{escape(cell.ref.href())}">[{escape(_source_name(cell.ref))}]</a>'
        "</td>"
    )
    return html, note


def _table(block: Table, lang: str) -> str:
    """A table rendered in the chosen language."""
    headers = block.headers_ar if lang == "ar" else block.headers_en
    caption = block.caption_ar if lang == "ar" else block.caption_en
    head = "".join(f"<th>{escape(name)}</th>" for name in headers)
    # A formula names its inputs by the cell they landed in, and the header row is
    # row one, so the first data row is row two - the same numbering the Word
    # export writes into the same table.
    addresses: dict[str, str] = {}
    values: dict[str, Decimal] = {}
    for row_index, row in enumerate(block.rows, start=2):
        for column_index, cell in enumerate(row, start=1):
            if isinstance(cell, NumberCell):
                addresses[cell.label_ar] = f"{column_letter(column_index)}{row_index}"
                values[cell.label_ar] = cell.value
    # خانات كل عمود من كل خلاياه، زي ما الورق بيعمل: صيغة واحدة للعمود.
    column_places_by_index: list[int | None] = []
    for column_index in range(len(headers)):
        in_column = [row[column_index] for row in block.rows if column_index < len(row)]
        numbers = [cell.value for cell in in_column if isinstance(cell, NumberCell)]
        if not numbers:
            column_places_by_index.append(None)
            continue
        measured = [cell for cell in in_column if isinstance(cell, (NumberCell, FormulaCell))]
        kinds = {is_money(cell.unit, cell.note_ar) for cell in measured}
        if len(kinds) > 1:
            column_places_by_index.append(None)
            continue
        unit = next((cell.unit for cell in measured if cell.unit), "")
        column_places_by_index.append(money_column_places(numbers, money=kinds.pop(), unit=unit))
    body = []
    notes = []
    for row in block.rows:
        cells = []
        for column_index, cell in enumerate(row):
            cell_places = (
                column_places_by_index[column_index]
                if column_index < len(column_places_by_index)
                else None
            )
            if isinstance(cell, NumberCell):
                cells.append(_number_cell(cell, lang, cell_places))
            elif isinstance(cell, FormulaCell):
                markup, note = _formula_cell(cell, lang, addresses, values, cell_places)
                cells.append(markup)
                notes.append(note)
            else:
                cells.append(f"<td>{escape(str(cell))}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    prefix = "المعادلة: " if lang == "ar" else "Formula: "
    footnote = "".join(
        f'<p class="formula-note" dir="ltr">{escape(prefix + note)}</p>' for note in notes
    )
    return (
        f"<table><caption>{escape(caption)}</caption><thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table>{footnote}"
    )


def _data_uri(path: str) -> str:
    """A drawn chart as a data URI, so the single document carries its picture.

    A path on the machine that built the report is not a picture a reader can
    see: the file is not next to the HTML, and the reader is usually on another
    computer.
    """
    image = Path(path)
    if not image.is_file():
        raise ReportError(f"the chart image is not on disk: {path}")
    mime = mimetypes.guess_type(image.name)[0] or "application/octet-stream"
    payload = base64.b64encode(image.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def _spec_text(path: str) -> str:
    """The chart's own spec, read so it can travel inside the page.

    A drawn chart is the picture *and* the JSON that produced it: the picture is
    what a reader sees, the spec is what lets them reproduce it. A path on the
    machine that built the report is neither, once the file has been mailed.
    """
    spec = Path(path)
    if not spec.is_file():
        raise ReportError(f"the chart spec is not on disk: {path}")
    return spec.read_text(encoding="utf-8")


def _figure(block: Figure, lang: str) -> str:
    """A chart: the drawn image when there is one, always the hook and caption."""
    caption = block.caption_ar if lang == "ar" else block.caption_en
    alt = block.alt_ar if lang == "ar" else block.alt_en
    image = ""
    # A drawn chart carries its spec inside the page; a hook that has not been
    # drawn yet still names the spec it waits for.
    if block.image_path:
        image = f'<img src="{escape(_data_uri(block.image_path))}" alt="{escape(alt or caption)}">'
        spec = f'data-spec="{escape(_spec_text(block.spec_path))}"'
    else:
        spec = f'data-spec-path="{escape(block.spec_path)}"'
    return (
        f'<figure data-chart-id="{escape(block.chart_id)}" {spec}>'
        f"{image}<figcaption>{escape(caption)}</figcaption></figure>"
    )


def _paragraph(block: Paragraph, lang: str) -> str:
    """A paragraph in the chosen language."""
    return f"<p>{escape(block.text_ar if lang == 'ar' else block.text_en)}</p>"


def _appendix(report: Report, lang: str, base: str) -> str:
    """The evidence table: every source, its file link, its page, its hash."""
    heading = "ملحق الأدلة" if lang == "ar" else "Evidence appendix"
    columns = (
        ("المصدر", "الملف", "الصفحة", "sha256")
        if lang == "ar"
        else ("Source", "File", "Page", "sha256")
    )
    rows = []
    for ref in report.sources():
        page = "" if ref.page is None else str(ref.page)
        rows.append(
            "<tr>"
            f"<td>{escape(_source_name(ref))}</td>"
            f'<td><a href="{escape(ref.href(base=base))}">{escape(ref.path)}</a></td>'
            f"<td>{escape(page)}</td>"
            f'<td><code dir="ltr">{escape(ref.sha256)}</code></td>'
            "</tr>"
        )
    head = "".join(f"<th>{escape(name)}</th>" for name in columns)
    return (
        f"<h2>{escape(heading)}</h2>"
        f'<table class="sources"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def to_html(report: Report, *, lang: str = "ar", base: str = "") -> str:
    """Render the report as one HTML document, RTL for Arabic and LTR for English."""
    if lang not in ("ar", "en"):
        raise ReportError(f"lang must be 'ar' or 'en', not {lang!r}")
    direction = "rtl" if lang == "ar" else "ltr"
    title = report.title_ar if lang == "ar" else report.title_en
    parts = [
        "<!DOCTYPE html>",
        f'<html lang="{lang}" dir="{direction}">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(title)}</title>",
        f"<style>{stylesheet()}</style>",
        "</head>",
        "<body>",
        f"<h1>{escape(title)}</h1>",
    ]
    if report.approval_flag:
        # فوق أي رقم: اللي بيقرأ التقرير لازم يعرف قبل ما يبدأ إن الأرقام مش معتمدة.
        parts.append(f'<p class="approval-flag" role="note">{escape(report.approval_flag)}</p>')
    for section in report.sections:
        heading = section.heading_ar if lang == "ar" else section.heading_en
        opening = ' class="new-page"' if section.break_before else ""
        parts.append(f"<h2{opening}>{escape(heading)}</h2>")
        for block in section.blocks:
            if isinstance(block, Table):
                parts.append(_table(block, lang))
            elif isinstance(block, Figure):
                parts.append(_figure(block, lang))
            else:
                parts.append(_paragraph(block, lang))
    parts.append(_appendix(report, lang, base))
    parts.append("</body></html>")
    return "\n".join(parts)


def write_html(report: Report, path: str | Path, *, lang: str = "ar", base: str = "") -> Path:
    """Render the report and write it to disk, like the other exporters."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_html(report, lang=lang, base=base), encoding="utf-8")
    return target
