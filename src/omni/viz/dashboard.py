"""The dashboard as data: layout, widgets, filters, parameters, drill-through.

A dashboard is a set of charts that agree on what is filtered. Keeping that
agreement in a model, rather than in a template, is what makes it checkable: the
layout must cover every widget exactly once without overlap, every filter must
name a real field, and every drill-through must point at a widget that exists.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from omni.core.ids import canonical_json, sha256_hex
from omni.viz.models import ChartSpec, Theme

__all__ = [
    "Bookmark",
    "Dashboard",
    "DashboardState",
    "DrillThrough",
    "FilterControl",
    "LayoutItem",
    "Parameter",
    "Selection",
    "Widget",
    "WidgetKind",
]

#: The layout grid: twelve columns is the widest that still reflows on a phone.
GRID_COLUMNS: int = 12
GRID_ROWS: int = 40

Label = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class WidgetKind(StrEnum):
    """What a widget is for."""

    CHART = "chart"
    KPI = "kpi"
    TABLE = "table"
    TEXT = "text"
    FILTER = "filter"


class LayoutItem(_Record):
    """Where a widget sits on the grid."""

    widget_id: str
    column: int = Field(ge=0, lt=GRID_COLUMNS)
    row: int = Field(ge=0, lt=GRID_ROWS)
    width: int = Field(ge=1, le=GRID_COLUMNS)
    height: int = Field(ge=1, le=GRID_ROWS)

    @model_validator(mode="after")
    def _inside_the_grid(self) -> LayoutItem:
        if self.column + self.width > GRID_COLUMNS:
            raise ValueError(f"widget {self.widget_id!r} runs past the last grid column")
        if self.row + self.height > GRID_ROWS:
            raise ValueError(f"widget {self.widget_id!r} runs past the last grid row")
        return self

    def overlaps(self, other: LayoutItem) -> bool:
        """True when two widgets would draw over each other."""
        return (
            self.column < other.column + other.width
            and other.column < self.column + self.width
            and self.row < other.row + other.height
            and other.row < self.row + self.height
        )


class FilterControl(_Record):
    """One control the reader can move."""

    field: str = Field(min_length=1, max_length=200)
    kind: Literal["select", "range", "search"] = "select"
    label_ar: Label
    label_en: Label
    widget_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _range_needs_numbers(self) -> FilterControl:
        if self.kind == "search" and self.field != "*":
            raise ValueError("a search control must declare field='*'")
        return self


class Parameter(_Record):
    """A named value the dashboard can substitute, declared with its default."""

    name: str = Field(min_length=1, max_length=80)
    default: str = Field(max_length=200)
    label_ar: Label
    label_en: Label


class DrillThrough(_Record):
    """A click that opens the rows behind a mark."""

    target_widget_id: str
    mapping: dict[str, str] = Field(min_length=1)
    label_ar: Label
    label_en: Label


class Bookmark(_Record):
    """A named state a reader can return to."""

    name: str = Field(min_length=1, max_length=120)
    selections: dict[str, list[str]] = Field(default_factory=dict)
    parameters: dict[str, str] = Field(default_factory=dict)


class Selection(_Record):
    """One filtered field: a set of values, a range, or both."""

    field: str = Field(min_length=1, max_length=200)
    values: tuple[str, ...] = ()
    low: float | None = None
    high: float | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Selection:
        if not self.values and self.low is None and self.high is None:
            raise ValueError(f"selection on {self.field!r} filters nothing")
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError(f"selection on {self.field!r} has low above high")
        return self


class DashboardState(_Record):
    """What the reader has done: selections, parameters, drill-through."""

    selections: tuple[Selection, ...] = ()
    parameters: dict[str, str] = Field(default_factory=dict)
    drilled_from: str | None = None

    def with_selection(self, selection: Selection) -> DashboardState:
        """Replace any selection on the same field, keeping the others."""
        kept = [item for item in self.selections if item.field != selection.field]
        return self.model_copy(update={"selections": (*kept, selection)})

    def without_selection(self, field: str) -> DashboardState:
        """Clear one field."""
        return self.model_copy(
            update={"selections": tuple(s for s in self.selections if s.field != field)}
        )


class Widget(_Record):
    """One tile: a chart, a number, a table, a note, or a filter."""

    widget_id: str = Field(min_length=1, max_length=120)
    kind: WidgetKind
    title_ar: Label
    title_en: Label
    spec: ChartSpec | None = None
    measure: str | None = Field(default=None, max_length=200)
    text_ar: str | None = Field(default=None, max_length=2000)
    text_en: str | None = Field(default=None, max_length=2000)
    filters: list[str] = Field(default_factory=list)
    drill_through: DrillThrough | None = None

    @model_validator(mode="after")
    def _kind_matches_payload(self) -> Widget:
        if self.kind is WidgetKind.CHART and self.spec is None:
            raise ValueError(f"chart widget {self.widget_id!r} has no spec")
        if self.kind is WidgetKind.KPI and not self.measure:
            raise ValueError(f"kpi widget {self.widget_id!r} has no measure")
        if self.kind is WidgetKind.TEXT and not (self.text_ar or self.text_en):
            raise ValueError(f"text widget {self.widget_id!r} has no text")
        return self


class Dashboard(_Record):
    """A complete dashboard: widgets, where they sit, and what filters them."""

    schema_version: Literal["1.0"] = "1.0"
    dashboard_id: str = Field(min_length=1, max_length=120)
    title_ar: Label
    title_en: Label
    widgets: list[Widget] = Field(min_length=1)
    layout: list[LayoutItem] = Field(min_length=1)
    filters: list[FilterControl] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)
    bookmarks: list[Bookmark] = Field(default_factory=list)
    theme: Theme = Field(default_factory=Theme)
    dataset_id: str = Field(min_length=1, max_length=200)
    dataset_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _layout_matches_widgets(self) -> Dashboard:
        widget_ids = [widget.widget_id for widget in self.widgets]
        if len(set(widget_ids)) != len(widget_ids):
            raise ValueError("widget ids must be unique")
        placed = [item.widget_id for item in self.layout]
        if sorted(placed) != sorted(widget_ids):
            missing = sorted(set(widget_ids) - set(placed))
            extra = sorted(set(placed) - set(widget_ids))
            raise ValueError(f"layout does not match widgets (missing={missing}, extra={extra})")
        return self

    @model_validator(mode="after")
    def _layout_does_not_overlap(self) -> Dashboard:
        for index, item in enumerate(self.layout):
            for other in self.layout[index + 1 :]:
                if item.overlaps(other):
                    raise ValueError(
                        f"widgets {item.widget_id!r} and {other.widget_id!r} overlap on the grid"
                    )
        return self

    @model_validator(mode="after")
    def _filters_and_drill_reference_real_widgets(self) -> Dashboard:
        known = {widget.widget_id for widget in self.widgets}
        for control in self.filters:
            for widget_id in control.widget_ids:
                if widget_id not in known:
                    raise ValueError(
                        f"filter {control.field!r} targets unknown widget {widget_id!r}"
                    )
        for widget in self.widgets:
            if (
                widget.drill_through is not None
                and widget.drill_through.target_widget_id not in known
            ):
                raise ValueError(
                    f"widget {widget.widget_id!r} drills into unknown widget "
                    f"{widget.drill_through.target_widget_id!r}"
                )
        return self

    @model_validator(mode="after")
    def _charts_share_one_dataset(self) -> Dashboard:
        for widget in self.widgets:
            if widget.spec is not None and widget.spec.data.dataset_hash != self.dataset_hash:
                raise ValueError(
                    f"widget {widget.widget_id!r} charts a different dataset than the dashboard"
                )
        return self

    @property
    def content_hash(self) -> str:
        """SHA-256 over the canonical form, so a dashboard can be pinned."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))

    def widget(self, widget_id: str) -> Widget:
        """Look up one widget by id."""
        for widget in self.widgets:
            if widget.widget_id == widget_id:
                return widget
        raise KeyError(widget_id)

    def spec_paths(self) -> dict[str, Any]:
        """Widget id to chart spec, for the renderer."""
        return {widget.widget_id: widget.spec for widget in self.widgets if widget.spec is not None}
