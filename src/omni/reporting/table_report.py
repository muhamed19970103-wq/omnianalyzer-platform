"""تقرير من الجدول المفتوح: هوية القياس، أرقام الأعمدة، ونتائج الفحص.

`build()` بيرفض أي رقم من غير مصدر على القرص ببصمة `sha256`. والجدول المفتوح
عرض في DuckDB مش ملف — فالتقرير ده بيصدّر الجدول الأول (بنفس المُصدِّر الستريمنج
بتاع الإكسل)، ويهشّه، وبعد كده يستشهد بالملف ده مصدرًا لكل رقم فيه.

اللي مش موجود مش بيتطبع: القسم اللي ماله بيانات بيتشال بالكامل، ومفيش قسم
بيطلع بصفر ولا «لا يوجد». والصياغة وصفية: «الجدول المقروء فيه كذا صف» مش
«البيانات سليمة» — الرأي لمحمد، مش للبرنامج.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, Final

from omni.branding.catalog import t
from omni.branding.counts import count_of
from omni.core.sql_ident import quote_name
from omni.fiscal.vat import INVOICES, LEDGER, RETURN
from omni.reporting.engine import build, number, paragraph, section, table
from omni.reporting.model import Report, ReportError
from omni.reporting.provenance import ProvenanceRef
from omni.reporting.templates import Template, blocks_for

#: The two quote characters a model wraps a table name in.
_QUOTED_PAIR: Final[int] = 2

__all__ = ["TableReport", "build_from_table", "numeric_columns", "write_report"]

#: معرّف المصدر الوحيد في التقرير: الملف اللي الجدول اتصدّر فيه.
SOURCE_ID = "table"


def _source_id() -> str:
    """اسم المصدر اللي القارئ بيشوفه في عمود «المصدر» وفي الملحق."""
    return t("report.table.source_id")


#: الأرقام في التقرير لاتينية كلها، زي أرقام الجدول والتواريخ.
_LATIN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _latin(text: str) -> str:
    """نص التقرير بأرقام لاتينية، حتى لو جاي من عدّ عربي."""
    return str(text).translate(_LATIN_DIGITS)


#: أسماء بتقول إن العمود معرّف مش مبلغ.
_ID_WORDS = ("id", "code", "رقم", "كود", "معرف", "مسلسل", "serial")

_NUMERIC = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "FLOAT",
    "DOUBLE",
    "REAL",
    "DECIMAL",
    "NUMERIC",
)


@dataclass(frozen=True)
class TableReport:
    """اللي اتصدّر: التقرير، ملفه، والملف المصدر اللي الأرقام بتشاور عليه."""

    report: Report
    path: Path
    source: Path
    rows: int
    columns: int
    numeric: tuple[str, ...]
    sha256: str


def _is_numeric(kind: str) -> bool:
    return str(kind).upper().startswith(_NUMERIC)


def _is_integer(kind: str) -> bool:
    return str(kind).upper().startswith(("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT"))


def _looks_like_id(name: str) -> bool:
    key = str(name).strip().lower()
    return any(word in key for word in _ID_WORDS)


def numeric_columns(connection: Any, view: str) -> tuple[str, ...]:
    """الأعمدة الرقمية اللي مجموعها ليه معنى: لا فاضية ولا معرّفات."""
    view = _plain(view)
    described = connection.execute(f"DESCRIBE {quote_name(view)}").fetchall()
    # The name is quoted by quote_name: the quote character is doubled, so a
    # header that carries one stays one identifier.
    rows = int(
        connection.execute(f"SELECT count(*) FROM {quote_name(view)}").fetchone()[0]  # noqa: S608
    )
    keep: list[str] = []
    for row in described:
        column, kind = str(row[0]), str(row[1])
        if not _is_numeric(kind) or _looks_like_id(column):
            continue
        quoted = quote_name(column)
        filled, distinct, low, high = connection.execute(
            f"SELECT count({quoted}), count(DISTINCT {quoted}), "  # noqa: S608
            f"min({quoted}), max({quoted}) FROM {quote_name(view)}"
        ).fetchone()
        # عمود كله فاضي مش عمود.
        if int(filled) == 0:
            continue
        # مفتاح بديل: عدد صحيح، كل قيمه مختلفة، ومداه مساوي عدد الصفوف — يعني
        # 1..n. «كل القيم مختلفة» لوحدها مش كفاية: في جدول 5 صفوف كل عمود مبلغ
        # بيطلع كل قيمه مختلفة، وكان هيشيل الأرقام اللي التقرير اتعمل عشانها.
        contiguous = _decimal(high) - _decimal(low) == Decimal(rows - 1)
        if _is_integer(kind) and int(distinct) == rows and contiguous:
            continue
        keep.append(column)
    return tuple(keep)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _plain(view: str) -> str:
    """اسم الجدول من غير التنصيص اللي الشاشة بتحطه قبل الاستعلام.

    الموديل بيدي الاسم منصّص وجاهز للاستعلام، والوحدة دي بتنصّصه بنفسها،
    فالاسم المنصّص مرتين كان بيطلع Parser Error لأي جدول فيه مسافة أو عربي.
    """
    name = str(view).strip()
    if len(name) >= _QUOTED_PAIR and name.startswith('"') and name.endswith('"'):
        return name[1:-1].replace('""', '"')
    return name


#: الكاتب المباشر بيبني ورقة XML على الـzip دفعة دفعة: مقاس ٣.٣× أسرع من
#: xlsxwriter على ١٠ مليون صف، وزمن التصدير كله تقريبًا هو الملف ده.
SOURCE_WRITER = "direct"


def _export_source(connection: Any, view: str, target: Path) -> Path:
    """صدّر الجدول لملف، عشان كل رقم يبقى مشاور على حاجة على القرص."""
    from omni.storage.xlsx_stream import export_query  # noqa: PLC0415 - المُصدِّر بيتحمّل عند التصدير

    export_query(
        connection,
        f"SELECT * FROM {quote_name(view)}",  # noqa: S608 - الاسم من وصف الجدول نفسه
        target,
        title=view,
        writer=SOURCE_WRITER,
    )
    return target


def _identity(  # noqa: PLR0917 - the identity of one row, read in order
    connection: Any, view: str, source: Path, sha: str, moment: datetime, name: str = ""
) -> str:
    rows = int(connection.execute(f"SELECT count(*) FROM {quote_name(view)}").fetchone()[0])  # noqa: S608
    columns = len(connection.execute(f"DESCRIBE {quote_name(view)}").fetchall())
    return t(
        "report.table.identity",
        name=name or view,
        rows=_latin(count_of(rows, "report.rows")),
        columns=_latin(count_of(columns, "report.columns")),
        moment=moment.strftime("%Y-%m-%d %H:%M"),
        file=source.name,
        sha=sha[:12],
    )


def _figures(connection: Any, view: str, columns: Sequence[str], ref: ProvenanceRef) -> Any:
    """صف لكل عمود رقمي: عدد القيم، المجموع، الأقل، الأكبر، المتوسط."""
    rows: list[tuple[object, ...]] = []
    for column in columns:
        quoted = quote_name(column)
        filled, total, low, high, mean = connection.execute(
            f"SELECT count({quoted}), sum({quoted}), min({quoted}), "  # noqa: S608
            f"max({quoted}), avg({quoted}) FROM {quote_name(view)}"
        ).fetchone()
        label = str(column)
        for measure, value in (
            ("count", int(filled)),
            ("sum", total),
            ("min", low),
            ("max", high),
            ("mean", mean),
        ):
            rows.append(
                (
                    f"{label} · {t(f'report.table.columns.{measure}')}",
                    number(
                        t(f"report.table.columns.{measure}"),
                        t(f"report.table.columns.{measure}"),
                        partial(_decimal, value),
                        unit="",
                        ref=ref,
                        # العدّ مش مبلغ: اسم العمود بيوصف اللي بيتجمّع،
                        # والخانة دي عدد صحيح مش فلوس.
                        note_ar="" if measure == "count" else label,
                    ),
                )
            )
    return table(
        t("report.table.figures.caption"),
        t("report.table.figures.caption"),
        [
            t("report.table.columns.measure"),
            t("report.table.columns.value"),
        ],
        [
            t("report.table.columns.measure"),
            t("report.table.columns.value"),
        ],
        rows,
    )


@dataclass(frozen=True)
class VatEvidence:
    """نتيجة مطابقة ض.ق.م الثلاثية كما عرضتها الشاشة، والمصادر التلاتة اللي اتقرت."""

    #: `omni.fiscal.vat.ThreeWayVat` زي ما رجع من `reconcile_three_way`.
    result: Any
    #: أسماء العروض التلاتة: الدفاتر، الإقرار، الفواتير.
    views: tuple[str, str, str]


def _vat_evidence_file(evidence: VatEvidence, path: Path) -> tuple[Path, str]:
    """سجّل نتيجة المطابقة في ملف جنب التقرير، ورجّع مساره وبصمته."""
    import json  # noqa: PLC0415 - محتاج JSON للتسجيل بس

    payload = {
        "views": {
            "ledger": evidence.views[0],
            "filed": evidence.views[1],
            "invoices": evidence.views[2],
        },
        "result": evidence.result.to_dict(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path, _sha256(path)


def _vat_block(evidence: VatEvidence, target: Path) -> tuple[list[Any], dict[str, Any]]:
    """قسم ض.ق.م: الأرقام من نتيجة المطابقة نفسها، ويتشال لو مفيش فترات."""
    result = evidence.result
    periods = tuple(getattr(result, "periods", ()) or ())
    if not periods:
        return [], {}
    record, sha = _vat_evidence_file(evidence, target.with_name(f"{target.stem}-vat.json"))
    ref = ProvenanceRef(
        source_id=t("report.table.vat.source_id"),
        path=record.name,
        sha256=sha,
        quote="reconcile_three_way",
        anchor="vat",
    )
    labels = (
        t("report.table.vat.ledger"),
        t("report.table.vat.filed"),
        t("report.table.vat.invoices"),
    )
    keys = (LEDGER, RETURN, INVOICES)
    rows = []
    for item in periods:
        cells = [str(item.period)]
        for key in keys:
            value = item.totals.get(key)
            label = labels[keys.index(key)]
            cells.append(
                number(
                    label,
                    label,
                    partial(_decimal, value),
                    unit="",
                    ref=ref,
                    note_ar=str(item.period),
                )
                if value is not None
                else ""
            )
        cells.append(t("report.table.vat.same") if item.agrees else t("report.table.vat.differs"))
        rows.append(tuple(cells))
    headers = [t("report.table.vat.period"), *labels, t("report.table.vat.status")]
    caption = t(
        "report.table.vat.caption",
        periods=_latin(count_of(len(periods), "report.table.vat.periods")),
    )
    # الأرقام بتشرح نفسها: عمود «الحالة» بيقول مين متساوي ومين فيه فرق،
    # فمفيش جملة تلخيص مكرّرة فوق الجدول.
    blocks: list[Any] = [table(caption, caption, headers, headers, rows)]
    names = dict(zip(keys, labels, strict=True))
    mismatches = tuple(getattr(result, "mismatches", ()) or ())
    if mismatches:
        m_rows = []
        for miss in mismatches:
            m_rows.append(
                (
                    str(miss.period),
                    f"{names.get(miss.left_source, miss.left_source)} / "
                    f"{names.get(miss.right_source, miss.right_source)}",
                    number(
                        t("report.table.vat.difference"),
                        t("report.table.vat.difference"),
                        partial(_decimal, miss.difference),
                        unit="",
                        ref=ref,
                        note_ar=str(miss.period),
                    ),
                )
            )
        m_headers = [
            t("report.table.vat.period"),
            t("report.table.vat.between"),
            t("report.table.vat.difference"),
        ]
        m_caption = t("report.table.vat.mismatch_caption")
        blocks.append(table(m_caption, m_caption, m_headers, m_headers, m_rows))
    return blocks, {
        ref.source_id: {
            "path": record.name,
            "sha256": sha,
            "quote": ref.quote,
            "anchor": ref.anchor,
        }
    }


def _findings_block(findings: Iterable[Any]) -> list[Any]:
    """جدول نتائج الفحص والضمان اللي اتشغّل على الجدول، لو فيه."""
    rows = [
        (
            str(getattr(finding, "title", "") or ""),
            str(getattr(getattr(finding, "severity", ""), "value", "")),
            _reference_words(finding),
        )
        for finding in findings
    ]
    if not rows:
        return []
    headers = [
        t("report.table.findings.title"),
        t("report.table.findings.severity"),
        t("report.table.findings.reference"),
    ]
    caption = t("report.table.findings.caption")
    return [table(caption, caption, headers, headers, rows)]


def _reference_words(finding: Any) -> str:
    """مرجع الملاحظة كما بيعرضه المحرك: صف وعمود ومفتاح ومبلغ."""
    reference = getattr(finding, "reference", None)
    if reference is None:
        return ""
    return " · ".join(
        str(part)
        for part in (
            getattr(reference, "column", ""),
            getattr(reference, "key", ""),
            getattr(reference, "amount", ""),
        )
        if part
    )


def _decimal(value: object) -> Decimal:
    """رقم التقرير زي ما القارئ بيكتبه: 1500 مش 1500.0، و300.5 مش 300.50."""
    if value is None:
        return Decimal("0")
    tidy = Decimal(str(value)).quantize(Decimal("0.000001")).normalize()
    if tidy == tidy.to_integral_value():
        return tidy.quantize(Decimal("1"))
    return tidy


def build_from_table(
    connection: Any,
    view: str,
    *,
    template: Template,
    out: str | Path,
    findings: Iterable[Any] = (),
    vat: VatEvidence | None = None,
    moment: datetime | None = None,
    client: str = "",
) -> TableReport:
    """ابنِ تقرير الجدول المفتوح بالقالب المختار، واكتبه، ورجّع مكانه."""
    view = _plain(view)
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    stamp = moment or datetime.now().astimezone()
    source = _export_source(connection, view, target.with_name(f"{target.stem}-source.xlsx"))
    sha = _sha256(source)
    ref = ProvenanceRef(
        source_id=_source_id(),
        path=source.name,
        sha256=sha,
        quote=f"{view} ({target.stem})",
        anchor=view,
    )
    columns = numeric_columns(connection, view)
    headings_ar = list(template.sections_ar)
    headings_en = list(template.sections_en)
    # كل قسم بياخد اللي بيخصه، والقسم اللي ماله حاجة بيتشال بالكامل: تقرير
    # فيه قسم فاضي بيبان ناقص، وتقرير فيه صفر كاذب أسوأ من الاتنين.
    summary = [paragraph(_identity(connection, view, source, sha, stamp, source.name), "")]
    figures = [_figures(connection, view, columns, ref)] if columns else []
    notes = _findings_block(findings)
    fiscal, vat_source = _vat_block(vat, target) if vat is not None else ([], {})
    evidence = [paragraph(t("report.table.evidence", sha=sha), "")]
    # كل قالب بيعلن البلوكات اللي بيحملها وبالترتيب؛ القالب مش نفس الشكل بعنوان
    # تاني: تقرير المراجعة مش بيحمل مطابقة ض.ق.م، والتقرير الضريبي مش بيحمل
    # ملاحظات المراجعة، والهندسي مش بيحمل ولا واحد منهم.
    available = {
        "identity": summary,
        "figures": figures,
        "findings": notes,
        "vat": fiscal,
        "evidence": evidence,
    }
    sections = []
    for index, key in enumerate(blocks_for(template.profession, len(headings_ar))):
        blocks = available.get(key, [])
        if not blocks or index >= len(headings_ar):
            continue
        sections.append(section(headings_ar[index], headings_en[index], blocks))
    report = build(
        template.title_ar,
        template.title_en,
        profession=template.profession,
        sections=sections,
        sources={
            ref.source_id: {
                "path": source.name,
                "sha256": sha,
                "quote": ref.quote,
                "anchor": ref.anchor,
            },
            **vat_source,
        },
        root=target.parent,
        client_ar=client,
        client_en=client,
        stamp=stamp.strftime("%Y-%m-%d"),
    )
    rows = int(connection.execute(f"SELECT count(*) FROM {quote_name(view)}").fetchone()[0])  # noqa: S608
    cols = len(connection.execute(f"DESCRIBE {quote_name(view)}").fetchall())
    return TableReport(
        report=report,
        path=target,
        source=source,
        rows=rows,
        columns=cols,
        numeric=columns,
        sha256=sha,
    )


#: الامتدادات اللي التقرير بيتكتب بيها، وكل واحد ليه مصدّر.
_SUFFIXES: Final[tuple[str, ...]] = (".docx", ".html", ".htm", ".pdf")


def write_report(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """اكتب التقرير بالصيغة اللي امتداد الملف بيقولها، وارفض أي امتداد تاني.

    قبل كده أي امتداد مش `.html` كان بيطلع وورد: `report.pdf` كان ملف وورد
    اسمه `.pdf`، والقارئ بيفتحه فيجد حاجة تانية غير اللي طلبها.
    """
    from omni.reporting.html import write_html  # noqa: PLC0415 - بيتحمّل عند الكتابة
    from omni.reporting.pdf import to_pdf  # noqa: PLC0415 - بيتحمّل عند الكتابة
    from omni.reporting.word import to_docx  # noqa: PLC0415 - بيتحمّل عند الكتابة

    target = Path(path)
    suffix = target.suffix.lower()
    if suffix in {".html", ".htm"}:
        return write_html(report, target, lang=lang)
    if suffix == ".pdf":
        return to_pdf(report, target, lang=lang)
    if suffix == ".docx":
        return to_docx(report, target, lang=lang)
    raise ReportError(
        f"مفيش مصدّر للامتداد {suffix or '(بدون امتداد)'}؛ المتاح: {', '.join(_SUFFIXES)}"
    )
