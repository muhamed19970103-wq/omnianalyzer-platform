"""A real sample report, so the pages can be looked at instead of trusted.

One command rebuilds the PDF, the HTML, the workbook and the page pictures:

    PYTHONPATH=src python examples/report-sample/build_sample.py --out /tmp/sample-out

It is not a test. A test asserts one thing about one cell; this builds the whole
document a client would receive, with three tables of three, six and twelve
columns, a drawn chart, a live formula and two real sources, so a person can
see what the report actually looks like on paper.
"""

# ruff: noqa: T201, S607 - a specimen prints its paths and runs tools on PATH

from __future__ import annotations

import argparse
import subprocess
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.reporting import engine, figures, html, pdf, statements, word, xlsx
from omni.reporting.model import Figure
from omni.reporting.provenance import ProvenanceRef, file_sha256
from omni.reporting.statements import AccountLine, CustomerStatement, StatementLine
from omni.viz.models import (
    Axis,
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
    Theme,
)

LEDGER_CSV = (
    "month,revenue,vat,expense,customers,invoices,collected,overdue\n"
    "2025-01,1250000.00,175000.00,980000.00,142,168,1100000.00,150000.00\n"
    "2025-02,1180000.00,165200.00,940000.00,138,155,1040000.00,140000.00\n"
    "2025-03,1340000.00,187600.00,1010000.00,151,174,1200000.00,140000.00\n"
    "2025-04,1295000.00,181300.00,995000.00,147,169,1180000.00,115000.00\n"
    "2025-05,1420000.00,198800.00,1080000.00,158,181,1290000.00,130000.00\n"
    "2025-06,1360000.00,190400.00,1050000.00,149,172,1240000.00,120000.00\n"
    "2025-07,1510000.00,211400.00,1120000.00,163,188,1380000.00,130000.00\n"
    "2025-08,1475000.00,206500.00,1105000.00,159,184,1340000.00,135000.00\n"
    "2025-09,1550000.00,217000.00,1150000.00,166,191,1420000.00,130000.00\n"
    "2025-10,1620000.00,226800.00,1190000.00,171,196,1490000.00,130000.00\n"
    "2025-11,1580000.00,221200.00,1170000.00,168,193,1450000.00,130000.00\n"
    "2025-12,1720000.00,240800.00,1240000.00,178,204,1580000.00,140000.00\n"
)

VAT_CSV = (
    "period,ledger,return,invoices,agrees\n"
    "2025-Q1,527800.00,527800.00,527800.00,true\n"
    "2025-Q2,570500.00,570500.00,570500.00,true\n"
    "2025-Q3,634900.00,634900.00,634900.00,true\n"
    "2025-Q4,688800.00,688800.00,688800.00,true\n"
)

#: ميزان مراجعة: مدين = دائن = ٣٥٠٥٠٠٠، وفيه أرصدة دائنة (سالبة).
TRIAL_BALANCE_CSV = (
    "code,name_ar,name_en,debit,credit\n"
    "1000,الصندوق,Cash,185000.00,0.00\n"
    "1100,العملاء,Customers,2380000.00,0.00\n"
    "1200,المخزون,Inventory,940000.00,0.00\n"
    "2000,الموردون,Suppliers,0.00,640000.00\n"
    "2100,ض.ق.م المستحقة,VAT payable,0.00,211600.00\n"
    "2200,قروض بنكية,Bank loans,0.00,449000.00\n"
    "3000,رأس المال,Capital,0.00,1200000.00\n"
    "3100,أرباح مرحلة,Retained earnings,0.00,1004400.00\n"
)

#: كشف حساب عميلين: حركات بتاريخها، والرصيد التراكمي بيتحسب بره طبقة التقارير.
STATEMENT_CSV = (
    "customer,opening,date,document,debit,credit\n"
    "شركة الأسكندرية للتجارة,0.00,2025-01-12,INV-1041,450000.00,0.00\n"
    "شركة الأسكندرية للتجارة,0.00,2025-02-03,REC-220,0.00,300000.00\n"
    "شركة الأسكندرية للتجارة,0.00,2025-03-15,INV-1122,275000.00,0.00\n"
    "شركة الأسكندرية للتجارة,0.00,2025-04-02,CN-118,0.00,75000.00\n"
    "توريدات القاهرة,120000.00,2025-01-20,INV-1055,320000.00,0.00\n"
    "توريدات القاهرة,120000.00,2025-02-18,REC-231,0.00,200000.00\n"
    "توريدات القاهرة,120000.00,2025-03-30,CN-121,0.00,40000.00\n"
)

#: التدفق النقدي الشهري: كل القيم سالبة، والرسم لازم يفضل مقروء.
NET_CASH = [-0.42, -0.31, -0.55, -0.18, -0.61, -0.27, -0.73, -0.35, -0.48, -0.22, -0.66, -0.39]

#: فروق المطابقة الشهرية: كل القيم صفر، وأسوأ حالة لمحور الرسم.
ZERO_DIFFS = [0.0] * 12

MONTHS = [
    "يناير",
    "فبراير",
    "مارس",
    "أبريل",
    "مايو",
    "يونيو",
    "يوليو",
    "أغسطس",
    "سبتمبر",
    "أكتوبر",
    "نوفمبر",
    "ديسمبر",
]
REVENUE = [1.25, 1.18, 1.34, 1.295, 1.42, 1.36, 1.51, 1.475, 1.55, 1.62, 1.58, 1.72]

CUSTOMERS = [
    ("شركة النيل للتجارة", "412000", "57680", "مكتمل", "٣٠ يوم", "412000", "0"),
    ("مؤسسة الدلتا", "288000", "40320", "مكتمل", "٣٠ يوم", "250000", "38000"),
    ("شركة الأسكندرية", "196500", "27510", "جزئي", "٤٥ يوم", "150000", "46500"),
    ("مخازن الصعيد", "174000", "24360", "مكتمل", "٦٠ يوم", "174000", "0"),
    ("توريدات القاهرة", "133500", "18690", "متأخر", "٦٠ يوم", "90000", "43500"),
]

MONTH_ROWS = [
    (
        "يناير",
        "1250000",
        "175000",
        "1075000",
        "980000",
        "95000",
        "7.6%",
        "142",
        "168",
        "1100000",
        "150000",
    ),
    (
        "فبراير",
        "1180000",
        "165200",
        "1014800",
        "940000",
        "74800",
        "6.3%",
        "138",
        "155",
        "1040000",
        "140000",
    ),
    (
        "مارس",
        "1340000",
        "187600",
        "1152400",
        "1010000",
        "142400",
        "10.6%",
        "151",
        "174",
        "1200000",
        "140000",
    ),
    (
        "أبريل",
        "1295000",
        "181300",
        "1113700",
        "995000",
        "118700",
        "9.2%",
        "147",
        "169",
        "1180000",
        "115000",
    ),
    (
        "مايو",
        "1420000",
        "198800",
        "1221200",
        "1080000",
        "141200",
        "9.9%",
        "158",
        "181",
        "1290000",
        "130000",
    ),
    (
        "يونيو",
        "1360000",
        "190400",
        "1169600",
        "1050000",
        "119600",
        "8.8%",
        "149",
        "172",
        "1240000",
        "120000",
    ),
    (
        "يوليو",
        "1510000",
        "211400",
        "1298600",
        "1120000",
        "178600",
        "11.8%",
        "163",
        "188",
        "1380000",
        "130000",
    ),
    (
        "أغسطس",
        "1475000",
        "206500",
        "1268500",
        "1105000",
        "163500",
        "11.1%",
        "159",
        "184",
        "1340000",
        "135000",
    ),
]


#: الخط اللي الورق بيطبع بيه، فمش بنرسم الرسمة بخط تاني. وأي حرف مش موجود فيه
#: بيتطبع مربع في الصورة، فاختبار العيّنة بيتأكد إن كل حرف في الرسمة موجود في الـcmap.
ARABIC_FAMILY = "Noto Naskh Arabic"

#: تاريخ العيّنة، والرسم بيحمل نفس التاريخ عشان يتولد تاني بنفس البايتات.
SAMPLE_STAMP = datetime(2026, 12, 10, tzinfo=UTC)


def _chart_spec(
    chart_id: str, title: str, y_title: str, ref: ProvenanceRef, row_count: int
) -> ChartSpec:
    """مواصفة الرسمة: الشهور على المحور الأفقي، والقيمة على الرأسي.

    كل رسمة بتحمل عنوان محورها هي، مش عنوان رسمة تانية: الرسمة اللي بتتطبع
    بعنوان «الإيراد» وهي تدفق نقدي بتوقف المحاسب عندها.
    """
    return ChartSpec(
        chart_id=chart_id,
        title_ar=title,
        title_en=title,
        mark=MarkType.COLUMN,
        data=DataRef(
            dataset_id=ref.source_id,
            dataset_hash=ref.sha256,
            row_count=row_count,
            columns=["الشهر", "القيمة"],
        ),
        encoding={
            Channel.X: FieldRef(field="الشهر", dtype="text"),
            Channel.Y: FieldRef(field="القيمة", dtype="money"),
        },
        axes=[
            Axis(channel=Channel.X, title_ar="الشهر", title_en="Month"),
            Axis(channel=Channel.Y, title_ar=y_title, title_en=y_title),
        ],
        theme=Theme(direction="rtl"),
        integrity=Integrity(plotted_row_count=row_count, source_row_count=row_count),
        created_at=SAMPLE_STAMP,
        provenance_node_id=ref.source_id,
        # الرسمة دي للورق: محدش بيعمل hover على ورقة، فالرقم لازم يكون على العمود.
        show_values=True,
    )


def _series_chart(  # noqa: PLR0917 - chart id, its numbers, and its labels
    out: Path,
    chart_id: str,
    values: list[float],
    title: str,
    ylabel: str,
    ref: ProvenanceRef,
    *,
    caption_ar: str | None = None,
    caption_en: str | None = None,
) -> Figure:
    """رسم أعمدة لسلسلة واحدة، بالراسم الحقيقي بتاع المنتج مش برسم محلي.

    العيّنة بتمشي على نفس الكود اللي الشاشة والتقرير بيمشوا عليه، فأي فرق بين
    الورق والشاشة بيبان هنا الأول.
    """
    rows = [{"الشهر": month, "القيمة": value} for month, value in zip(MONTHS, values, strict=True)]
    spec = _chart_spec(chart_id, title, ylabel, ref, len(rows))
    return figures.figure_for(
        spec,
        rows,
        out,
        caption_ar=caption_ar,
        caption_en=caption_en,
    )


def _draw_chart(out: Path, ref: ProvenanceRef) -> Figure:
    """رسم الإيراد الشهري، ومعاه السبيك اللي رسمه."""
    return _series_chart(
        out,
        "revenue-2025",
        REVENUE,
        "الإيراد الشهري ٢٠٢٥",
        "الإيراد: مليون جنيه",
        ref,
        caption_ar="الإيراد الشهري ٢٠٢٥ — المصدر: دفتر الأستاذ",
        caption_en="Monthly revenue 2025 (EGP millions)",
    )


def _sources(
    out: Path,
) -> tuple[dict[str, Any], ProvenanceRef, ProvenanceRef, ProvenanceRef, ProvenanceRef]:
    """Two real files on disk, each with the hash the report will check."""
    folder = out / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    ledger = folder / "ledger-2025.csv"
    vat = folder / "vat-return-2025.csv"
    balance = folder / "trial-balance-2025.csv"
    statement = folder / "statements-2025.csv"
    ledger.write_text(LEDGER_CSV, encoding="utf-8")
    vat.write_text(VAT_CSV, encoding="utf-8")
    balance.write_text(TRIAL_BALANCE_CSV, encoding="utf-8")
    statement.write_text(STATEMENT_CSV, encoding="utf-8")
    declared = {
        "ledger-2025": {
            "path": "sources/ledger-2025.csv",
            "sha256": file_sha256(ledger),
            "title": "دفتر الأستاذ العام ٢٠٢٥ — تصدير من نظام العميل",
            "quote": "2025-01,1250000.00,175000.00,980000.00",
        },
        "vat-return-2025": {
            "path": "sources/vat-return-2025.csv",
            "sha256": file_sha256(vat),
            "title": "إقرار ض.ق.م ربع سنوي ٢٠٢٥ — نسخة مقدمة للمصلحة",
            "quote": "2025-Q1,527800.00,527800.00,527800.00,true",
        },
        "trial-balance-2025": {
            "path": "sources/trial-balance-2025.csv",
            "sha256": file_sha256(balance),
            "title": "ميزان المراجعة ٢٠٢٥ — تصدير من نظام العميل",
            "quote": "1100,العملاء,Customers,2380000.00,0.00",
        },
        "statements-2025": {
            "path": "sources/statements-2025.csv",
            "sha256": file_sha256(statement),
            "title": "كشوف حساب العملاء ٢٠٢٥ — تصدير من نظام العميل",
            "quote": "شركة الأسكندرية للتجارة,0.00,2025-01-12,INV-1041,450000.00,0.00",
        },
    }
    ledger_ref = ProvenanceRef(
        source_id="ledger-2025",
        path="sources/ledger-2025.csv",
        sha256=declared["ledger-2025"]["sha256"],
        title=declared["ledger-2025"]["title"],
        quote=declared["ledger-2025"]["quote"],
    )
    vat_ref = ProvenanceRef(
        source_id="vat-return-2025",
        path="sources/vat-return-2025.csv",
        sha256=declared["vat-return-2025"]["sha256"],
        title=declared["vat-return-2025"]["title"],
        quote=declared["vat-return-2025"]["quote"],
    )
    balance_ref = ProvenanceRef(
        source_id="trial-balance-2025",
        path="sources/trial-balance-2025.csv",
        sha256=declared["trial-balance-2025"]["sha256"],
        title=declared["trial-balance-2025"]["title"],
        quote=declared["trial-balance-2025"]["quote"],
    )
    statement_ref = ProvenanceRef(
        source_id="statements-2025",
        path="sources/statements-2025.csv",
        sha256=declared["statements-2025"]["sha256"],
        title=declared["statements-2025"]["title"],
        quote=declared["statements-2025"]["quote"],
    )
    return declared, ledger_ref, vat_ref, balance_ref, statement_ref


def build(out: Path) -> dict[str, Path]:
    """Write the specimen and return what it wrote."""
    out.mkdir(parents=True, exist_ok=True)
    declared, ledger_ref, vat_ref, balance_ref, statement_ref = _sources(out)
    chart = _draw_chart(out, ledger_ref)

    def money(label: str, value: str) -> Any:
        return engine.number(
            label,
            label,
            lambda v=Decimal(value): v,
            unit="جنيه",
            ref=ledger_ref,
            places=2,
        )

    def count(label: str, value: str) -> Any:
        return engine.number(
            label, label, lambda v=Decimal(value): v, unit="فاتورة", ref=ledger_ref
        )

    summary = engine.table(
        "الأرقام الرئيسية",
        "Key figures",
        ["البيان", "القيمة", "ملاحظة"],
        ["Item", "Value", "Note"],
        [
            ["إيراد يناير", money("إيراد يناير", "1250000"), "مطابق للدفتر"],
            ["إيراد فبراير", money("إيراد فبراير", "1180000"), "مطابق للدفتر"],
            [
                "إجمالي يناير وفبراير",
                engine.formula(
                    "إجمالي يناير وفبراير",
                    "january and february",
                    "{إيراد يناير} + {إيراد فبراير}",
                    dependencies=("إيراد يناير", "إيراد فبراير"),
                    unit="جنيه",
                    ref=ledger_ref,
                ),
                "معادلة حيّة",
            ],
            [
                "ض.ق.م الربع الأول",
                engine.number(
                    "ض.ق.م الربع الأول",
                    "q1 vat",
                    lambda: Decimal("527800.00"),
                    unit="جنيه",
                    ref=vat_ref,
                    places=2,
                ),
                "من الإقرار",
            ],
            ["عدد فواتير يناير وفبراير", count("عدد فواتير يناير وفبراير", "323"), "٣٢٣ فاتورة"],
        ],
    )

    customers = engine.table(
        "أهم خمسة عملاء",
        "Top five customers",
        ["العميل", "الإيراد", "ض.ق.م", "الحالة", "شروط السداد", "المحصّل", "المتأخر"],
        ["Customer", "Revenue", "VAT", "Status", "Terms", "Collected", "Overdue"],
        [
            [
                name,
                money(f"{name} إيراد", revenue),
                money(f"{name} ض.ق.م", vat),
                status,
                terms,
                money(f"{name} محصّل", collected),
                money(f"{name} متأخر", overdue),
            ]
            for name, revenue, vat, status, terms, collected, overdue in CUSTOMERS
        ],
    )

    movements = engine.table(
        "حركة ٢٠٢٥ شهرًا بشهر",
        "Monthly movement 2025",
        [
            "الشهر",
            "الإيراد",
            "ض.ق.م",
            "الصافي",
            "المصروف",
            "الربح",
            "الهامش",
            "العملاء",
            "الفواتير",
            "المحصّل",
            "المتأخر",
            "الحالة",
        ],
        [
            "Month",
            "Revenue",
            "VAT",
            "Net",
            "Expense",
            "Profit",
            "Margin",
            "Customers",
            "Invoices",
            "Collected",
            "Overdue",
            "Status",
        ],
        [
            [
                name,
                money(f"إيراد {name}", revenue),
                money(f"ض.ق.م {name}", vat),
                money(f"صافي {name}", net),
                money(f"مصروف {name}", expense),
                money(f"ربح {name}", profit),
                margin,
                count(f"عملاء {name}", clients),
                count(f"فواتير {name}", invoices),
                money(f"تحصيل {name}", collected),
                money(f"متأخر {name}", overdue),
                "مكتمل" if name != "أغسطس" else "مراجعة",
            ]
            for (
                name,
                revenue,
                vat,
                net,
                expense,
                profit,
                margin,
                clients,
                invoices,
                collected,
                overdue,
            ) in MONTH_ROWS
        ],
    )

    report = engine.build(
        "تقرير المراجعة الداخلية — السنة المالية ٢٠٢٥",
        "Internal audit report — financial year 2025",
        profession="audit",
        sections=[
            engine.section(
                "١. الملخص التنفيذي",
                "1. Executive summary",
                [
                    engine.paragraph(
                        "يغطي هذا التقرير الفترة من يناير إلى ديسمبر ٢٠٢٥، ويستند إلى دفتر "
                        "الأستاذ العام المستخرج من نظام العميل وإلى الإقرارات الربع سنوية المقدمة "
                        "للمصلحة. كل رقم في التقرير يحمل مصدره، ومجموع الإيراد مطابق لما ورد في "
                        "الإقرارات الأربعة دون فروق.",
                        "This report covers January to December 2025.",
                    ),
                    engine.paragraph(
                        "لم يظهر فرق في مطابقة ض.ق.م الثلاثية بين الدفاتر والإقرار والفواتير في أي "
                        "ربع، والمتأخرات تمثل ٩.٤٪ من إجمالي الإيراد السنوي.",
                        "No VAT difference appeared in any quarter.",
                    ),
                    summary,
                ],
            ),
            engine.section(
                "٢. تفصيل العملاء",
                "2. Customer detail",
                [customers],
            ),
            engine.section(
                "٣. توزيع الإيراد الشهري",
                "3. Monthly revenue",
                [chart],
            ),
            engine.section(
                "٤. حركة الحسابات الشهرية",
                "4. Monthly ledger movement",
                [
                    engine.paragraph(
                        "الجدول التالي يعرض حركة كل شهر على حدة: الإيراد، والضريبة، والصافي، "
                        "والمصروف، والربح، والهامش، وعدد العملاء، وعدد الفواتير، والتحصيل، "
                        "والمتأخر، وحالة الشهر.",
                        "Monthly movement, month by month.",
                    ),
                    movements,
                ],
            ),
            engine.section(
                "٥. ملاحظات المراجعة",
                "5. Audit notes",
                [
                    engine.paragraph(
                        "١) المتأخرات تتركز في عميلين: شركة الأسكندرية وتوريدات القاهرة، "
                        "ومجموعها ٩٠٠٠٠ جنيه، ويوصى بمتابعة تحصيلها قبل إقفال السنة.",
                        "1) Overdue amounts concentrate in two customers.",
                    ),
                    engine.paragraph(
                        "٢) شهر أغسطس لسه تحت المراجعة، وأرقامه في الجدول أعلاه مبدئية.",
                        "2) August is still under review.",
                    ),
                    engine.paragraph(
                        "٣) ض.ق.م المسجل في الدفاتر مطابق للمقدم في الإقرارات الأربعة، ولا يوجد "
                        "ما يستوجب تعديل إقرار سابق.",
                        "3) Recorded VAT matches the filed returns.",
                    ),
                ],
            ),
        ],
        sources=declared,
        root=out,
        client_ar="شركة النيل للتجارة والتوزيع",
        client_en="Nile Trading & Distribution",
        stamp="2026-12-10",
    )

    written = {
        "docx": word.to_docx(report, out / "report.docx", lang="ar"),
        "pdf": pdf.to_pdf(report, out / "report.pdf", lang="ar"),
        "xlsx": xlsx.to_xlsx(report, out / "report.xlsx", lang="ar"),
        "html": out / "report.html",
        "chart": Path(chart.image_path or ""),
    }
    written["html"].write_text(html.to_html(report, lang="ar"), encoding="utf-8")
    for page in out.glob("page-*.png"):
        page.unlink()
    subprocess.run(  # noqa: S603 - fixed argument list, no shell
        ["pdftoppm", "-png", "-r", "110", str(written["pdf"]), str(out / "page")],
        check=True,
    )
    written.update(_accounting(out, balance_ref, statement_ref, ledger_ref))
    return written


#: أسماء العملاء بالإنجليزي للعناوين، والكشوف بتتطبع بالعربي.
CUSTOMER_EN = {
    "شركة الأسكندرية للتجارة": "Alexandria Trading",
    "توريدات القاهرة": "Cairo Supplies",
}


def _trial_balance(out: Path, ref: ProvenanceRef) -> Any:
    """ميزان المراجعة من ملفه: الأرقام بتتقري، والرصيد والمجاميع بتتحسب بره التقارير."""
    accounts = [
        AccountLine(
            code,
            name_ar,
            name_en,
            Decimal(debit),
            Decimal(credit),
            Decimal(debit) - Decimal(credit),
        )
        for code, name_ar, name_en, debit, credit in (
            line.split(",") for line in TRIAL_BALANCE_CSV.strip().splitlines()[1:]
        )
    ]
    return statements.trial_balance(
        accounts=accounts,
        debit_total=sum((line.debit for line in accounts), Decimal(0)),
        credit_total=sum((line.credit for line in accounts), Decimal(0)),
        balance_total=sum((line.balance for line in accounts), Decimal(0)),
        ref=ref,
        root=out,
        client_ar="شركة النيل للتجارة والتوزيع",
        client_en="Nile Trading & Distribution",
        stamp="2026-12-10",
        as_of_ar="٣١ ديسمبر ٢٠٢٥",
        as_of_en="31 December 2025",
        note_ar="الحسابات الدائنة أرصدتها بين قوسين، والمدين موجب.",
        note_en="Credit balances are in parentheses.",
    )


def _statements(out: Path, ref: ProvenanceRef) -> Any:
    """كشف حساب لكل عميل، والرصيد التراكمي بيتحسب هنا بره طبقة التقارير."""
    grouped: dict[str, tuple[Decimal, list[tuple[str, str, Decimal, Decimal]]]] = {}
    for customer, opening, date, document, debit, credit in (
        line.split(",") for line in STATEMENT_CSV.strip().splitlines()[1:]
    ):
        _, movements = grouped.setdefault(customer, (Decimal(opening), []))
        movements.append((date, document, Decimal(debit), Decimal(credit)))
    customers = []
    for customer, (opening, movements) in grouped.items():
        running = opening
        lines = []
        for date, document, debit, credit in movements:
            running = running + debit - credit
            lines.append(StatementLine(date, document, debit, credit, running))
        customers.append(
            CustomerStatement(
                customer_ar=customer,
                customer_en=CUSTOMER_EN.get(customer, customer),
                opening=opening,
                closing=running,
                lines=tuple(lines),
            )
        )
    return statements.customer_statement(
        customers=customers,
        ref=ref,
        root=out,
        client_ar="شركة النيل للتجارة والتوزيع",
        client_en="Nile Trading & Distribution",
        stamp="2026-12-10",
    )


def _hard_charts(out: Path, ref: ProvenanceRef) -> Any:
    """رسمين للحالتين اللي بيكسرا المحور عادةً: كله سالب، وكله صفر."""
    cash_chart = _series_chart(
        out,
        "net-cash-2025",
        NET_CASH,
        "صافي التدفق النقدي الشهري ٢٠٢٥",
        "الصافي: مليون جنيه",
        ref,
        caption_ar="صافي التدفق النقدي الشهري ٢٠٢٥ — المصدر: دفتر الأستاذ",
        caption_en="Monthly net cash flow 2025",
    )
    zero_chart = _series_chart(
        out,
        "zero-diffs-2025",
        ZERO_DIFFS,
        "فروق المطابقة الشهرية ٢٠٢٥",
        "الفرق: جنيه",
        ref,
        caption_ar="فروق المطابقة الشهرية ٢٠٢٥ — المصدر: دفتر الأستاذ",
        caption_en="Monthly reconciliation differences 2025",
    )

    return engine.build(
        "رسوم بيانية — حالات صعبة على المحور",
        "Charts — axis edge cases",
        profession="audit",
        sections=[
            engine.section(
                "١. كل القيم سالبة",
                "1. Every value negative",
                [
                    engine.paragraph(
                        "التدفق النقدي سالب في كل شهور السنة. المحور لازم يفضل مقروء، "
                        "والأعمدة تحت الصفر، والأرقام فوقها مش جواها.",
                        "Every month is negative.",
                    ),
                    cash_chart,
                ],
            ),
            engine.section(
                "٢. كل القيم صفر",
                "2. Every value zero",
                [
                    engine.paragraph(
                        "مفيش فرق في أي شهر. الرسم لازم يطلع بلا خطأ، والمحور يفضل مقروء.",
                        "Every month is zero.",
                    ),
                    zero_chart,
                ],
            ),
        ],
        sources={ref.source_id: {"path": ref.path, "sha256": ref.sha256, "page": ref.page}},
        root=out,
        client_ar="شركة النيل للتجارة والتوزيع",
        client_en="Nile Trading & Distribution",
        stamp="2026-12-10",
    )


def _accounting(
    out: Path, balance_ref: ProvenanceRef, statement_ref: ProvenanceRef, ledger_ref: ProvenanceRef
) -> dict[str, Path]:
    """التقريرين المحاسبيين والرسمين، كل واحد بملفاته وصفحاته المصوّرة."""
    written: dict[str, Path] = {}
    for name, report in (
        ("trial-balance", _trial_balance(out, balance_ref)),
        ("statements", _statements(out, statement_ref)),
        ("charts", _hard_charts(out, ledger_ref)),
    ):
        written[f"{name}.pdf"] = pdf.to_pdf(report, out / f"{name}.pdf", lang="ar")
        written[f"{name}.docx"] = word.to_docx(report, out / f"{name}.docx", lang="ar")
        page = out / f"{name}.html"
        page.write_text(html.to_html(report, lang="ar"), encoding="utf-8")
        written[f"{name}.html"] = page
        # الإكسل كمان، عشان الأرقام السالبة بين قوسين تبان في البرنامج مش على الورق بس.
        written[f"{name}.xlsx"] = xlsx.to_xlsx(report, out / f"{name}.xlsx", lang="ar")
        subprocess.run(  # noqa: S603 - fixed argument list, no shell
            ["pdftoppm", "-png", "-r", "110", str(out / f"{name}.pdf"), str(out / name)],
            check=True,
        )
    return written


def main() -> None:
    """Write the specimen and print what landed where."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="sample-out", help="where the files go")
    arguments = parser.parse_args()
    out = Path(arguments.out).resolve()
    written = build(out)
    for name, path in written.items():
        print(f"{name}: {path}  {path.stat().st_size:,} B")
    pages = sorted(out.glob("page-*.png"))
    print(f"pages: {len(pages)}")
    for page in pages:
        print(f"  {page.name}  {page.stat().st_size:,} B")


if __name__ == "__main__":
    main()
