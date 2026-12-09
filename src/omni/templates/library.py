"""The template library itself: personas, designs and their checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The design format these templates are written in.
DESIGN_VERSION = 1

#: Every mark a card may ask for, mirroring ``omni.viz.models.MarkType``.
MARKS: tuple[str, ...] = (
    "bar",
    "column",
    "line",
    "area",
    "point",
    "tick",
    "box",
    "violin",
    "heatmap",
    "treemap",
    "sunburst",
    "sankey",
    "waterfall",
    "funnel",
    "radar",
    "gauge",
    "bullet",
    "pareto",
    "control_chart",
    "candlestick",
    "gantt",
    "map",
    "network",
    "calendar_heatmap",
    "small_multiples",
    "histogram",
    "pie",
    "donut",
)

#: The people the library is written for, in the order the gallery shows them.
PERSONAS: tuple[str, ...] = (
    "محاسب قانوني",
    "محلل مالي",
    "مراجع داخلي",
    "مدير مخزون",
    "مدير مبيعات",
)

SPAN_MIN = 1
SPAN_MAX = 12


@dataclass(frozen=True)
class Template:
    """One ready-made dashboard."""

    template_id: str
    name: str
    description: str
    persona: str
    design: dict[str, Any]
    tags: tuple[str, ...] = field(default_factory=tuple)

    def as_payload(self) -> dict[str, Any]:
        """The plain dictionary the interface receives."""
        return {
            "id": self.template_id,
            "name": self.name,
            "description": self.description,
            "persona": self.persona,
            "tags": list(self.tags),
            "design": self.design,
        }


def _card(mark: str, title: str, span: int, row: int, column: int) -> dict[str, Any]:
    """One card in the designer's own format."""
    return {"mark": mark, "title": title, "span": span, "row": row, "column": column}


def _design(
    cards: list[dict[str, Any]],
    filters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A complete design payload at the current version."""
    return {"version": DESIGN_VERSION, "cards": cards, "filters": filters or []}


_LIBRARY: tuple[Template, ...] = (
    Template(
        template_id="monthly-close",
        name="الإقفال الشهري",
        description="أعمدة للإجماليات، خط للتطور، وخريطة حرارية للتوزيع حسب المنطقة.",
        persona="محاسب قانوني",
        design=_design(
            [
                _card("column", "الإجمالي الشهري", 6, 0, 0),
                _card("line", "التطور على مدار العام", 6, 0, 1),
                _card("heatmap", "التوزيع حسب المنطقة", 12, 1, 0),
            ],
            [{"field": "الشهر", "low": None, "high": None}],
        ),
        tags=("إقفال", "قوائم مالية"),
    ),
    Template(
        template_id="variance-review",
        name="تحليل الانحراف",
        description="مقارنة الفعلي بالمخطط، مع خط للاتجاه ونقاط للقيم الشاذة.",
        persona="محلل مالي",
        design=_design(
            [
                _card("column", "الفعلي مقابل المخطط", 8, 0, 0),
                _card("point", "القيم الشاذة", 4, 0, 1),
                _card("line", "الاتجاه ربع السنوي", 12, 1, 0),
            ],
            [{"field": "الفترة", "low": None, "high": None}],
        ),
        tags=("انحراف", "موازنة"),
    ),
    Template(
        template_id="transaction-risk",
        name="مخاطر المعاملات",
        description="خريطة حرارية للمخاطر، أعمدة للأهمية، وصندوق لتوزيع القيم.",
        persona="مراجع داخلي",
        design=_design(
            [
                _card("heatmap", "مصفوفة المخاطر", 7, 0, 0),
                _card("box", "توزيع القيم", 5, 0, 1),
                _card("bar", "أعلى المخاطر", 12, 1, 0),
            ],
            [{"field": "درجة المخاطرة", "low": 0.5, "high": None}],
        ),
        tags=("مخاطر", "مراجعة"),
    ),
    Template(
        template_id="stock-movement",
        name="حركة المخزون",
        description="خط للحركة اليومية، مساحة للرصيد، وأعمدة للأصناف الأكثر دورانًا.",
        persona="مدير مخزون",
        design=_design(
            [
                _card("line", "الحركة اليومية", 6, 0, 0),
                _card("area", "الرصيد التراكمي", 6, 0, 1),
                _card("bar", "الأصناف الأكثر دورانًا", 12, 1, 0),
            ],
            [{"field": "الصنف", "low": None, "high": None}],
        ),
        tags=("مخزون", "دوران"),
    ),
    Template(
        template_id="sales-performance",
        name="أداء المبيعات",
        description="أعمدة للمبيعات، خط للنمو، ومساحة شجرية للحصص.",
        persona="مدير مبيعات",
        design=_design(
            [
                _card("column", "المبيعات حسب الشهر", 6, 0, 0),
                _card("line", "نمو المبيعات", 6, 0, 1),
                _card("treemap", "الحصص حسب المنتج", 12, 1, 0),
            ],
            [{"field": "المنتج", "low": None, "high": None}],
        ),
        tags=("مبيعات", "حصص"),
    ),
)


def list_templates() -> tuple[Template, ...]:
    """Every template in the library, in display order."""
    return _LIBRARY


def get_template(template_id: str) -> Template:
    """One template by id; a missing id is an error, not a silent empty."""
    for template in _LIBRARY:
        if template.template_id == template_id:
            return template
    raise KeyError(f"no template with id {template_id!r}")


def personas() -> tuple[str, ...]:
    """Every persona that has at least one template."""
    return tuple(persona for persona in PERSONAS if templates_for(persona))


def templates_for(persona: str) -> tuple[Template, ...]:
    """The templates written for one persona."""
    return tuple(template for template in _LIBRARY if template.persona == persona)


def as_payload(templates: tuple[Template, ...] | None = None) -> list[dict[str, Any]]:
    """The library as plain dictionaries, ready to hand to the interface."""
    chosen = _LIBRARY if templates is None else templates
    return [template.as_payload() for template in chosen]


def validate_design(payload: dict[str, Any]) -> list[str]:
    """Every problem with a design payload; an empty list means it is valid."""
    problems: list[str] = []
    if payload.get("version") != DESIGN_VERSION:
        problems.append(f"نسخة غير مدعومة: {payload.get('version')!r}")
    cards = payload.get("cards")
    if not isinstance(cards, list) or not cards:
        problems.append("التصميم بلا بطاقات")
        cards = []
    for position, card in enumerate(cards):
        if not isinstance(card, dict):
            problems.append(f"بطاقة {position + 1}: ليست قاموسًا")
            continue
        mark = card.get("mark")
        if mark not in MARKS:
            problems.append(f"بطاقة {position + 1}: نوع رسم غير معروف {mark!r}")
        span = card.get("span", SPAN_MIN)
        if not isinstance(span, int) or not SPAN_MIN <= span <= SPAN_MAX:
            problems.append(f"بطاقة {position + 1}: عرض غير صالح {span!r}")
        for key in ("row", "column"):
            value = card.get(key, 0)
            if not isinstance(value, int) or value < 0:
                problems.append(f"بطاقة {position + 1}: {key} غير صالح {value!r}")
    filters = payload.get("filters", [])
    if not isinstance(filters, list):
        problems.append("المرشحات ليست قائمة")
        filters = []
    for position, item in enumerate(filters):
        if not isinstance(item, dict) or not isinstance(item.get("field"), str):
            problems.append(f"مرشح {position + 1}: بلا اسم حقل")
    return problems
