"""جملة التجميع على الرسم بتسمّي العمود اللي القارئ شايفه، مش التعبير الداخلي.

العيب اللي الاختبارات دي بتحرسه: الصندوق جوه الرسمة والسطر تحتها كانوا بيكتبوا
`sum(amount)`، واللي بيقرا التقرير مش شايف في الجدول عمود اسمه `amount`.
الكلمة بتاعة التجميع من المحرك، والاسم من العمود.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
from tests.factories import chart_spec

from omni.viz import render
from omni.viz.models import Aggregate, Channel, DataRef, FieldRef, Integrity
from omni.viz.shaping import aggregate_label
from omni.viz.templates import DatasetContract, build, required_columns

matplotlib.use("Agg")

#: صفوف قالب المراجعة، بالعربي زي ما بتوصل من الجدول.
AUDIT_ROWS = [
    {"finding_type": "مخالفة ضريبية", "severity": "عالية", "amount": 48250.0, "period": "2026-10"},
    {"finding_type": "قصور مستندي", "severity": "متوسطة", "amount": 159075.0, "period": "2026-10"},
    {"finding_type": "خطأ ترحيل", "severity": "منخفضة", "amount": 23820.0, "period": "2026-10"},
]


def _contract(**overrides: object) -> DatasetContract:
    data: dict[str, object] = {
        "dataset_id": "dataset:audit",
        "dataset_hash": "a" * 64,
        "columns": required_columns("audit_overview"),
        "row_count": len(AUDIT_ROWS),
    }
    data.update(overrides)
    return DatasetContract(**data)  # type: ignore[arg-type]


def _template_charts() -> list[object]:
    dashboard = build("audit_overview", _contract(label_ar="ملاحظات المراجعة"))
    return [
        widget.spec for widget in dashboard.widgets if getattr(widget, "spec", None) is not None
    ]


def test_the_word_is_the_reader_word_not_the_function_name() -> None:
    assert aggregate_label(Aggregate.SUM, "المبلغ") == "مجموع المبلغ"
    assert aggregate_label(Aggregate.COUNT, "المبلغ") == "عدد القيم في المبلغ"


def test_every_aggregate_the_engine_allows_has_a_word() -> None:
    for aggregate in Aggregate:
        written = aggregate_label(aggregate, "المبلغ")
        assert aggregate.value not in written, written
        assert "المبلغ" in written, written


def test_a_chart_never_prints_the_aggregate_expression(tmp_path: Path) -> None:
    spec = chart_spec(
        data=DataRef(
            dataset_id="dataset:sales",
            dataset_hash="a" * 64,
            row_count=2,
            columns=["month", "amount"],
        ),
        encoding={
            Channel.X: FieldRef(field="month", dtype="text"),
            Channel.Y: FieldRef(
                field="amount",
                dtype="money",
                aggregate=Aggregate.SUM,
                label_ar="المبلغ",
                label_en="Amount",
            ),
        },
        integrity=Integrity(
            aggregated=True,
            aggregation_labels=["مجموع المبلغ"],
            plotted_row_count=12,
            source_row_count=12,
        ),
    )
    rows = [{"month": "يناير", "amount": 10.0}, {"month": "فبراير", "amount": 20.0}]
    result = render.render(spec, rows, tmp_path / "wording.png", strict=False)

    assert "sum(" not in result.integrity_text
    assert "مجموع المبلغ" in result.integrity_text
    # مرة واحدة: الصندوق بيقولها، والسطر تحتها مش بيعيدها
    assert result.integrity_text.count("مجموع المبلغ") == 1


def test_the_catalogue_template_names_its_aggregation_with_the_column() -> None:
    labels = [spec.integrity.aggregation_labels for spec in _template_charts()]  # type: ignore[attr-defined]
    assert ["مجموع المبلغ"] in labels


def test_the_source_line_uses_the_dataset_name_when_the_app_has_one(tmp_path: Path) -> None:
    spec = next(
        spec
        for spec in _template_charts()  # type: ignore[attr-defined]
        if spec.mark.value == "column"
    )
    result = render.render(spec, AUDIT_ROWS, tmp_path / "named.png", strict=False)

    assert "ملاحظات المراجعة" in result.integrity_text
    assert "dataset:audit" not in result.integrity_text


def test_a_dataset_without_a_name_prints_no_source_line(tmp_path: Path) -> None:
    """معرّف داخلي مالوش مكان على شاشة محاسب: يا اسم، يا مفيش سطر."""
    dashboard = build("audit_overview", _contract())
    spec = next(
        widget.spec
        for widget in dashboard.widgets
        if getattr(widget, "spec", None) is not None and widget.spec.mark.value == "column"
    )
    result = render.render(spec, AUDIT_ROWS, tmp_path / "unnamed.png", strict=False)

    assert "dataset:audit" not in result.integrity_text
    assert "مصدر البيانات" not in result.integrity_text
