"""HTML output that is right-to-left correct, with every number linked to its source.

Arabic runs in an RTL document; Latin numbers and units are isolated in an LTR
span so a figure such as 3.785412 does not get its decimal point or its minus
sign reordered by the bidi algorithm. Every number carries a link to the page
of the saved source it was read from.
"""

from __future__ import annotations

from decimal import Decimal
from html import escape
from pathlib import Path
from typing import Any, Final

from omni.reporting.model import Figure, NumberCell, Paragraph, Report, ReportError, Table

__all__ = ["to_html", "write_html"]

STYLE = """
body { font-family: "Segoe UI", "Noto Naskh Arabic", sans-serif;
       margin: 2rem; line-height: 1.7; }
h1 { font-size: 1.6rem; }
h2 { font-size: 1.2rem; margin-top: 1.8rem;
     border-bottom: 1px solid #ccc; }
table { border-collapse: collapse; width: 100%; margin: 0.8rem 0; }
th, td { border: 1px solid #bbb; padding: 0.4rem 0.6rem; text-align: start; }
td.num, th.num { text-align: end; }
.num { font-variant-numeric: tabular-nums; }
a.src { font-size: 0.8rem; margin-inline-start: 0.4rem; }
figure { margin: 1rem 0; padding: 0.6rem; border: 1px dashed #999; }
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
    """الرقم فلوس؟ إما الوحدة عملة، أو اسم العمود بيقول كده."""
    if unit.strip() in MONEY_UNITS:
        return True
    name = column.strip().lower()
    return any(word in name for word in _MONEY_WORDS)


def _number_text(value: Any, unit: str = "", column: str = "") -> str:
    """رقم في التقرير: فاصلة آلاف دايماً، والدقة على حسب الوحدة.

    الفلوس بخانتين، وأي وحدة تانية بدقتها (لحد ست خانات) مع حذف الأصفار
    الزايدة من الآخر: 0.003785412 تظهر 0.003785، مش 0.00.
    """
    number = Decimal(str(value))
    if _is_money(unit, column):
        return f"{number:,.2f}"
    text = f"{number:,.6f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _number_cell(cell: NumberCell, lang: str) -> str:
    """One figure: the value in an LTR island, the unit, and the source link."""
    label = cell.label_ar if lang == "ar" else cell.label_en
    unit = f' <span class="unit" dir="ltr">{escape(cell.unit)}</span>' if cell.unit else ""
    return (
        f'<td class="num" title="{escape(label)}">'
        f'<span class="num" dir="ltr">'
        f"{escape(_number_text(cell.value, cell.unit, cell.note_ar))}</span>{unit}"
        f'<a class="src" href="{escape(cell.ref.href())}">[{escape(cell.ref.source_id)}]</a>'
        "</td>"
    )


def _table(block: Table, lang: str) -> str:
    """A table rendered in the chosen language."""
    headers = block.headers_ar if lang == "ar" else block.headers_en
    caption = block.caption_ar if lang == "ar" else block.caption_en
    head = "".join(f"<th>{escape(name)}</th>" for name in headers)
    body = []
    for row in block.rows:
        cells = []
        for cell in row:
            if isinstance(cell, NumberCell):
                cells.append(_number_cell(cell, lang))
            else:
                cells.append(f"<td>{escape(str(cell))}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f"<table><caption>{escape(caption)}</caption><thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def _figure(block: Figure, lang: str) -> str:
    """A chart: the drawn image when there is one, always the hook and caption."""
    caption = block.caption_ar if lang == "ar" else block.caption_en
    alt = block.alt_ar if lang == "ar" else block.alt_en
    image = ""
    if block.image_path:
        image = f'<img src="{escape(block.image_path)}" alt="{escape(alt or caption)}">'
    return (
        f'<figure data-chart-id="{escape(block.chart_id)}" data-spec="{escape(block.spec_path)}">'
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
            f"<td>{escape(ref.source_id)}</td>"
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
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{escape(title)}</h1>",
    ]
    for section in report.sections:
        heading = section.heading_ar if lang == "ar" else section.heading_en
        parts.append(f"<h2>{escape(heading)}</h2>")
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
