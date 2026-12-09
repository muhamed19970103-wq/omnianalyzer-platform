"""Build the sample report used for the visual and golden checks."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from omni.reporting import engine, html, pdf, word, xlsx
from omni.reporting.provenance import ProvenanceRef, file_sha256

ROOT = Path(__file__).resolve().parents[1]


def sample() -> object:
    """A three-figure accountant report with one derived total."""
    nist = Path("docs/sources/nist-sp811-2008.pdf")
    spc = Path("docs/sources/spc-cran-sixsigma-shewhart-constants.pdf")
    gallon = ProvenanceRef(
        source_id="nist-sp811",
        path=str(nist),
        sha256=file_sha256(ROOT / nist),
        page=62,
        quote="gallon (US liquid)",
    )
    d2 = ProvenanceRef(
        source_id="spc-cran",
        path=str(spc),
        sha256=file_sha256(ROOT / spc),
        page=1,
        quote="d2",
    )
    first = engine.number(
        "الجالون الأمريكي (م3)",
        "US gallon (m3)",
        lambda: Decimal("0.003785412"),
        unit="m3",
        ref=gallon,
    )
    second = engine.number(
        "جالونان (م3)", "two gallons (m3)", lambda: Decimal("0.007570824"), unit="m3", ref=gallon
    )
    total = engine.formula(
        "المجموع (م3)",
        "total (m3)",
        "{الجالون الأمريكي (م3)} + {جالونان (م3)}",
        dependencies=("الجالون الأمريكي (م3)", "جالونان (م3)"),
        unit="m3",
        ref=gallon,
    )
    constant = engine.number(
        "ثابت d2 (n=5)", "d2 constant (n=5)", lambda: Decimal("2.326"), unit="-", ref=d2
    )
    conversions = engine.table(
        "تحويلات الحجم",
        "volume conversions",
        ["البند", "القيمة"],
        ["Item", "Value"],
        [["الجالون الأمريكي (م3)", first], ["جالونان (م3)", second], ["المجموع (م3)", total]],
    )
    charts = engine.table(
        "ثوابت d2",
        "quality control constants",
        ["البند", "القيمة"],
        ["Item", "Value"],
        [["ثابت d2 (n=5)", constant]],
    )
    sections = [
        engine.section("التحويلات", "Conversions", [conversions]),
        engine.section("ثوابت ضبط الجودة", "Quality control", [charts]),
    ]
    sources = {
        "nist-sp811": {"path": str(nist), "sha256": gallon.sha256, "page": 62},
        "spc-cran": {"path": str(spc), "sha256": d2.sha256, "page": 1},
    }
    return engine.build(
        "تقرير عيّنة للمرحلة الحادية عشرة",
        "phase eleven sample report",
        profession="accountant",
        sections=sections,
        sources=sources,
        root=str(ROOT),
    )


def main() -> None:
    """Write the four exports and a page image."""
    report = sample()
    out = Path("/downloads")
    html.write_html(report, out / "phase11-sample.html")
    xlsx.to_xlsx(report, out / "phase11-sample.xlsx")
    word.to_docx(report, out / "phase11-sample.docx")
    pdf_path = pdf.to_pdf(report, out / "phase11-sample.pdf")
    import pymupdf

    document = pymupdf.open(pdf_path)
    document[0].get_pixmap(dpi=130).save(out / "phase11-sample-p1.png")
    print(f"pages={document.page_count} bytes={pdf_path.stat().st_size}")


if __name__ == "__main__":
    main()
