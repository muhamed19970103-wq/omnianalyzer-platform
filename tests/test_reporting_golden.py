"""Golden report, provenance links, and numbers that match the engine."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from omni.reporting import engine, html
from omni.reporting.model import NumberCell, Report, ReportError, Table
from omni.reporting.provenance import ProvenanceError, ProvenanceRef, file_sha256

GOLDEN = Path("tests/golden/report_golden.json")
SOURCE = Path("docs/sources/nist-sp811-2008.pdf")


def _shown(value: object) -> str:
    """الرقم زي ما بيتعرض في الصفحة: ست خانات عشرية بحد أقصى، بلا أصفار زايدة."""
    number = Decimal(str(value))
    text = f"{number:,.6f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _report() -> Report:
    """The report the golden file was taken from."""
    ref = ProvenanceRef(
        source_id="nist-sp811",
        path=str(SOURCE),
        sha256=file_sha256(SOURCE),
        page=62,
        quote="gallon (US liquid)",
    )
    first = engine.number(
        "الجالون (م3)", "gallon (m3)", lambda: Decimal("0.003785412"), unit="m3", ref=ref
    )
    second = engine.number(
        "جالونان (م3)", "two gallons (m3)", lambda: Decimal("0.007570824"), unit="m3", ref=ref
    )
    total = engine.formula(
        "المجموع (م3)",
        "total (m3)",
        "{الجالون (م3)} + {جالونان (م3)}",
        dependencies=("الجالون (م3)", "جالونان (م3)"),
        unit="m3",
        ref=ref,
    )
    table = engine.table(
        "تحويلات",
        "conversions",
        ["البند", "القيمة"],
        ["Item", "Value"],
        [["الجالون (م3)", first], ["جالونان (م3)", second], ["المجموع (م3)", total]],
    )
    section = engine.section("الوحدات", "Units", [table])
    return engine.build(
        "تقرير ذهبي",
        "golden report",
        profession="engineer",
        sections=[section],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_golden_report_matches_the_stored_copy() -> None:
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert _report().to_dict() == expected


def test_golden_report_is_stable_across_two_builds() -> None:
    assert json.dumps(_report().to_dict(), sort_keys=True) == json.dumps(
        _report().to_dict(), sort_keys=True
    )


def test_every_number_equals_the_engine_value() -> None:
    report = _report()
    reference = next(iter(report.numbers())).ref
    recomputed = {
        "الجالون (م3)": engine.number(
            "الجالون (م3)", "gallon (m3)", lambda: Decimal("0.003785412"), unit="m3", ref=reference
        ).value,
        "جالونان (م3)": engine.number(
            "جالونان (م3)",
            "two gallons (m3)",
            lambda: Decimal("0.007570824"),
            unit="m3",
            ref=reference,
        ).value,
    }
    for cell in report.numbers():
        assert str(cell.value) == str(recomputed[cell.label_ar])


def test_every_provenance_link_lands_on_a_real_page() -> None:
    report = _report()
    assert report.check() is None
    pages = pymupdf.open(SOURCE).page_count
    for cell in report.numbers():
        assert cell.ref.href().endswith(f"#page={cell.ref.page}")
        assert 1 <= cell.ref.page <= pages
        assert cell.ref.verify(Path()) is None


def test_a_changed_hash_is_caught() -> None:
    broken = ProvenanceRef(
        source_id="nist-sp811",
        path=str(SOURCE),
        sha256="0" * 64,
        page=62,
    )
    with pytest.raises(ProvenanceError, match="hashes to"):
        broken.verify(Path())


def test_html_keeps_every_number_isolated_and_linked() -> None:
    page = html.to_html(_report())
    assert 'dir="rtl"' in page
    for cell in _report().numbers():
        # الرقم بيتقصّر لست خانات عشرية مع حذف الأصفار الزايدة (قرار محمد).
        assert f'dir="ltr">{_shown(cell.value)}' in page
        assert cell.ref.href() in page


def test_html_refuses_a_source_outside_the_index() -> None:
    stray = ProvenanceRef(source_id="ghost", path=str(SOURCE), sha256="0" * 64, page=1)
    table = Table(
        caption_ar="t",
        caption_en="t",
        headers_ar=("البند", "القيمة"),
        headers_en=("Item", "Value"),
        rows=(
            ("x", NumberCell(label_ar="x", label_en="x", value=Decimal(1), unit="-", ref=stray)),
        ),
    )
    section = engine.section("s", "s", [table])
    with pytest.raises(ReportError):
        engine.build("t", "t", profession="engineer", sections=[section], sources={}, root=".")
