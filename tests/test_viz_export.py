"""Exports, dashboard pages, accessibility and the report embedding."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pptx import Presentation
from tests.factories import chart_spec

from omni.reporting import engine, figures, word
from omni.reporting import html as report_html
from omni.reporting.provenance import ProvenanceRef, file_sha256
from omni.viz import export
from omni.viz.dashboard import WidgetKind
from omni.viz.palettes import check_contrast, contrast_ratio
from omni.viz.templates import DatasetContract, build

COLUMNS = (
    "finding_type",
    "severity",
    "amount",
    "period",
    "declared",
    "assessed",
    "difference",
    "line_item",
    "current",
    "prior",
    "revenue",
    "target",
    "sample",
    "measurement",
    "feature",
    "value",
)
CONTRACT = DatasetContract("dataset:sales", "a" * 64, COLUMNS, 40)


def chart_rows() -> list[dict[str, object]]:
    """Rows for the factory chart, which encodes month and total."""
    return [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]


def rows() -> list[dict[str, object]]:
    """Forty rows covering every column a template reads."""
    findings = ["نقص مستندات", "خطأ تسجيل", "تأخر سداد", "تجاوز صلاحية"]
    return [
        {
            "finding_type": findings[index % 4],
            "severity": ["عالية", "متوسطة", "منخفضة"][index % 3],
            "amount": 1000.0 + index * 37,
            "period": f"2026-{index % 12 + 1:02d}",
            "declared": 500.0 + index,
            "assessed": 520.0 + index,
            "difference": 20.0,
            "line_item": ["إيراد", "تكلفة", "أصل", "التزام"][index % 4],
            "current": 900.0 + index,
            "prior": 800.0 + index,
            "revenue": 1500.0 + index,
            "target": 1600.0,
            "sample": f"S{index % 10}",
            "measurement": 12.0 + (index % 7) * 0.3,
            "feature": ["f1", "f2", "f3", "f4"][index % 4],
            "value": 3.5 + index * 0.1,
        }
        for index in range(40)
    ]


def frames_for(dashboard) -> dict[str, object]:
    """Chart rows per widget, plus a KPI string."""
    data = rows()
    frames: dict[str, object] = {}
    for widget in dashboard.widgets:
        if widget.kind is WidgetKind.CHART and widget.spec is not None:
            fields = {ref.field for ref in widget.spec.encoding.values()}
            frames[widget.widget_id] = pd.DataFrame(
                [{field: record[field] for field in fields} for record in data]
            )
        elif widget.kind is WidgetKind.KPI:
            frames[widget.widget_id] = "1,234.00"
    return frames


@pytest.mark.parametrize("fmt", ["png", "svg", "pdf"])
def test_export_writes_a_real_file(tmp_path: Path, fmt: str) -> None:
    target = tmp_path / f"chart.{fmt}"
    written = export.export_chart(chart_spec(), chart_rows(), target)
    payload = written.read_bytes()
    assert written.stat().st_size > 1000
    if fmt == "png":
        assert payload.startswith(b"\x89PNG")
    elif fmt == "pdf":
        assert payload.startswith(b"%PDF")
    else:
        assert b"<svg" in payload[:400]


def test_unknown_format_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="is not one of"):
        export.export_chart(chart_spec(), chart_rows(), tmp_path / "chart.webp")


def test_dashboard_html_is_right_to_left_and_self_contained(tmp_path: Path) -> None:
    dashboard = build("audit_overview", CONTRACT)
    page = export.export_dashboard_html(
        dashboard, frames_for(dashboard), tmp_path / "dash.html", source_rows=pd.DataFrame(rows())
    )
    text = page.read_text(encoding="utf-8")
    assert 'dir="rtl"' in text
    assert "<svg" in text
    assert text.count("<section") == len(dashboard.widgets)
    assert "<table><caption>" in text
    # self-contained: no script, no stylesheet link, no remote image
    assert "<script" not in text
    assert "<link" not in text
    assert 'src="http' not in text


def test_dashboard_html_has_labels_and_visible_focus(tmp_path: Path) -> None:
    dashboard = build("audit_overview", CONTRACT)
    text = export.export_dashboard_html(
        dashboard, frames_for(dashboard), tmp_path / "dash.html"
    ).read_text(encoding="utf-8")
    assert ":focus-visible" in text
    assert 'class="skip"' in text
    for index, control in enumerate(dashboard.filters):
        assert f'for="filter-{index}-{control.field}"' in text
        assert f'id="filter-{index}-{control.field}"' in text


def test_kpi_numbers_stay_left_to_right(tmp_path: Path) -> None:
    dashboard = build("audit_overview", CONTRACT)
    text = export.export_dashboard_html(
        dashboard, frames_for(dashboard), tmp_path / "dash.html"
    ).read_text(encoding="utf-8")
    assert '<p class="kpi" dir="ltr">1,234.00</p>' in text


def test_dashboard_pptx_has_one_slide_per_chart(tmp_path: Path) -> None:
    dashboard = build("executive_kpi", CONTRACT)
    frames = frames_for(dashboard)
    images = {
        widget.widget_id: export.export_chart(
            widget.spec, frames[widget.widget_id], tmp_path / f"{widget.widget_id}.png"
        )
        for widget in dashboard.widgets
        if widget.kind is WidgetKind.CHART and widget.spec is not None
    }
    deck = export.export_dashboard_pptx(dashboard, images, tmp_path / "deck.pptx")
    presentation = Presentation(str(deck))
    assert len(presentation.slides) == len(images) + 1
    notes = [slide.notes_slide.notes_text_frame.text for slide in presentation.slides]
    assert any("chart_id=" in text for text in notes)


def test_palette_contrast_is_measured_not_claimed() -> None:
    assert contrast_ratio("#0072B2", "#FFFFFF") >= 3.0
    assert contrast_ratio("#F0E442", "#FFFFFF") < 3.0
    failing = check_contrast("okabe_ito")
    assert any("#F0E442" in entry for entry in failing)


def test_figure_embedding_puts_the_chart_in_the_report(tmp_path: Path) -> None:
    source = Path("docs/sources/nist-sp811-2008.pdf")
    digest = file_sha256(source)
    reference = ProvenanceRef("nist-sp811", str(source), digest, page=62)
    figure = figures.figure_for(chart_spec(), chart_rows(), tmp_path / "charts")
    assert Path(figure.image_path or "").exists()
    assert Path(figure.spec_path).exists()
    cell = engine.number(
        "الجالون",
        "gallon",
        lambda: __import__("decimal").Decimal("0.003785412"),
        unit="m3",
        ref=reference,
    )
    table = engine.table(
        "تحويل", "conversion", ["البند", "القيمة"], ["Item", "Value"], [["الجالون", cell]]
    )
    section = engine.section("الوحدات", "Units", [table, figure])
    report = engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[section],
        sources={"nist-sp811": {"path": str(source), "sha256": digest, "page": 62}},
        root=".",
    )
    page = report_html.to_html(report)
    assert "<img" in page
    assert f'data-chart-id="{figure.chart_id}"' in page
    document = word.to_docx(report, tmp_path / "report.docx")
    assert document.stat().st_size > 20_000


def test_a_kpi_shows_a_number_not_the_raw_float(tmp_path: Path) -> None:
    """الـKPI في الصفحة المصدَّرة رقم مقروء، مش مجموع float خام.

    العيب المقاس: مجموع 14,000.00 من مبالغ بيتجمع float فبيوصل 13999.999999963004،
    والصفحة كانت بتطبع الرقم كده بالمليمتر — في داشبورد بيتبعت لعميل.
    """
    dashboard = build("audit_overview", CONTRACT)
    frames = frames_for(dashboard)
    for widget in dashboard.widgets:
        if widget.kind is WidgetKind.KPI:
            frames[widget.widget_id] = 13999.999999963004
    text = export.export_dashboard_html(dashboard, frames, tmp_path / "d.html").read_text(
        encoding="utf-8"
    )

    assert "13,999.999999963004" not in text
    assert "13999.999999963004" not in text
    assert "14,000.00" in text
