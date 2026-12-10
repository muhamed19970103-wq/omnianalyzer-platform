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
from decimal import Decimal
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

from omni.reporting import engine, html, pdf, word, xlsx
from omni.reporting.provenance import ProvenanceRef, file_sha256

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


def _arabic_font() -> FontProperties | None:
    """The font the pages use, so the chart is not a different typeface."""
    found = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        ["fc-match", "-f", "%{file}", ARABIC_FAMILY],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return FontProperties(fname=found, size=10) if found else None


def _draw_chart(out: Path) -> tuple[Path, Path]:
    """The monthly revenue chart, drawn, with the spec that produced it."""
    font = _arabic_font()
    spec = out / "revenue-2025.json"
    spec.write_text(
        __import__("json").dumps(
            {
                "chart_id": "revenue-2025",
                "type": "bar",
                "data": {"months": MONTHS, "revenue_millions": REVENUE},
                "axes": {"x": "الشهر", "y": "الإيراد: مليون جنيه"},
                "title": "الإيراد الشهري ٢٠٢٥",
                "source": "ledger-2025",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    picture = out / "revenue-2025.png"
    figure, axis = plt.subplots(figsize=(7.2, 3.2), dpi=170)
    # matplotlib shapes Arabic itself; the months read right to left like the page.
    bars = axis.bar(MONTHS[::-1], REVENUE[::-1], color="#1f5f8b")
    axis.set_xticks(range(len(MONTHS)))
    axis.set_xticklabels(MONTHS[::-1], fontproperties=font, fontsize=8)
    axis.set_ylabel("الإيراد: مليون جنيه", fontproperties=font, fontsize=9)
    axis.set_title("الإيراد الشهري ٢٠٢٥", fontproperties=font, fontsize=11)
    for bar, value in zip(bars, REVENUE[::-1], strict=True):
        axis.text(
            bar.get_x() + bar.get_width() / 2,
            value + 0.02,
            f"{value:.2f}",
            ha="center",
            va="bottom",
            fontsize=7,
        )
    axis.set_ylim(0, 2.0)
    axis.grid(axis="y", color="#dddddd", linewidth=0.6)
    axis.set_axisbelow(True)
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    figure.tight_layout()
    figure.savefig(picture, bbox_inches="tight")
    plt.close(figure)
    return picture, spec


def _sources(out: Path) -> tuple[dict[str, Any], ProvenanceRef, ProvenanceRef]:
    """Two real files on disk, each with the hash the report will check."""
    folder = out / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    ledger = folder / "ledger-2025.csv"
    vat = folder / "vat-return-2025.csv"
    ledger.write_text(LEDGER_CSV, encoding="utf-8")
    vat.write_text(VAT_CSV, encoding="utf-8")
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
    return declared, ledger_ref, vat_ref


def build(out: Path) -> dict[str, Path]:
    """Write the specimen and return what it wrote."""
    out.mkdir(parents=True, exist_ok=True)
    declared, ledger_ref, vat_ref = _sources(out)
    picture, spec = _draw_chart(out)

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

    hook = engine.figure(
        "revenue-2025",
        str(spec),
        "الإيراد الشهري ٢٠٢٥ — المصدر: دفتر الأستاذ",
        "Monthly revenue 2025 (EGP millions)",
    )
    chart = type(hook)(
        chart_id=hook.chart_id,
        spec_path=hook.spec_path,
        caption_ar=hook.caption_ar,
        caption_en=hook.caption_en,
        image_path=str(picture),
        alt_ar="رسم بياني للإيراد الشهري",
        alt_en="monthly revenue chart",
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
        "chart": picture,
    }
    written["html"].write_text(html.to_html(report, lang="ar"), encoding="utf-8")
    for page in out.glob("page-*.png"):
        page.unlink()
    subprocess.run(  # noqa: S603 - fixed argument list, no shell
        ["pdftoppm", "-png", "-r", "110", str(written["pdf"]), str(out / "page")],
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
