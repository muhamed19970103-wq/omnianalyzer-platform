"""Lint that rejects charts which mislead, before anything is drawn.

A truncated baseline, a log axis over non-positive values, a comparison of two
charts on different scales: each of these makes a true number tell a false
story. The rules live here so a renderer cannot skip them and a reviewer can
read the list of checks instead of trusting the pictures.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from omni.viz.models import Axis, ChartSpec, MarkType, ScaleType
from omni.viz.palettes import MIN_CONTRAST, check_contrast

__all__ = ["ChartLintError", "LintIssue", "Severity", "assert_clean", "lint", "lint_comparison"]

#: Marks whose length encodes the value: a baseline away from zero lies about it.
BASELINE_MARKS = frozenset(
    {
        MarkType.BAR,
        MarkType.COLUMN,
        MarkType.AREA,
        MarkType.HISTOGRAM,
        MarkType.WATERFALL,
        MarkType.PARETO,
        MarkType.FUNNEL,
    }
)


class Severity(StrEnum):
    """How bad a finding is."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class LintIssue:
    """One finding, with the sentence a reader would see."""

    code: str
    severity: Severity
    message_ar: str
    message_en: str
    chart_id: str

    def __str__(self) -> str:
        """One line a log can carry."""
        return f"{self.code} [{self.severity}] {self.chart_id}: {self.message_en}"


class ChartLintError(ValueError):
    """Raised when a chart fails a rule that must never ship."""

    def __init__(self, issues: Sequence[LintIssue]) -> None:
        """Keep every finding so a caller can report all of them, not the first."""
        self.issues = tuple(issues)
        codes = ", ".join(sorted({issue.code for issue in self.issues}))
        super().__init__(f"chart lint failed: {codes}")


def _axis(spec: ChartSpec, channel_value: str) -> Axis | None:
    for axis in spec.axes:
        if axis.channel.value == channel_value:
            return axis
    return None


def lint(spec: ChartSpec, *, values: Sequence[float] | None = None) -> tuple[LintIssue, ...]:
    """Every finding for one chart.

    ``values`` is the measured column when the caller has it: a log scale over
    values that include zero or a negative number is only detectable with data.
    """
    issues: list[LintIssue] = []
    chart = spec.chart_id

    def add(code: str, severity: Severity, message_ar: str, message_en: str) -> None:
        issues.append(LintIssue(code, severity, message_ar, message_en, chart))

    for scale in spec.scales:
        if scale.channel.value not in ("x", "y"):
            continue
        axis = _axis(spec, scale.channel.value)
        truncated = scale.domain is not None and scale.domain[0] > 0
        declared = axis is not None and axis.truncation.policy == "explicit_break"
        if (
            scale.channel.value == "y"
            and spec.mark in BASELINE_MARKS
            and truncated
            and not scale.zero
            and not declared
        ):
            add(
                "LINT001",
                Severity.ERROR,
                "المحور الرأسي لا يبدأ من الصفر ورسم يعتمد على الطول: الفرق يبدو أكبر مما هو.",
                "y axis does not start at zero on a length-encoded mark: the "
                "difference looks larger than it is.",
            )
        if scale.type is ScaleType.LOG and values is not None and any(v <= 0 for v in values):
            add(
                "LINT002",
                Severity.ERROR,
                "مقياس لوغاريتمي على قيم صفرية أو سالبة لا يمكن قراءته.",
                "log scale over zero or negative values cannot be read.",
            )

    for axis in spec.axes:
        if axis.truncation.policy == "explicit_break" and not axis.truncation.declared_in_label:
            add(
                "LINT003",
                Severity.ERROR,
                "محور مكسور بلا إعلان في العنوان: قراءة خاطئة مضمونة.",
                "broken axis without a label: the reader cannot know the axis is broken.",
            )

    if spec.integrity.aggregated and not spec.integrity.aggregation_labels:
        add(
            "LINT004",
            Severity.ERROR,
            "تجميع بلا تسمية: التحويل مخفي عن القارئ.",
            "aggregation without labels: the transformation is hidden.",
        )

    if spec.integrity.downsampling is not None and spec.integrity.plotted_row_count is None:
        add(
            "LINT005",
            Severity.ERROR,
            "اختزال بلا عدد نقاط مرسومة.",
            "downsampling without a plotted point count.",
        )

    background = "#101418" if spec.theme.dark_mode else "#FFFFFF"
    failing = check_contrast(spec.theme.palette_id, background=background)
    if failing:
        add(
            "LINT006",
            Severity.WARNING,
            f"ألوان تحت حد التباين 3:1 ({', '.join(failing)}): ترسم بحدود داكنة.",
            f"colours below the 3:1 contrast floor ({', '.join(failing)}): "
            "drawn with a dark outline.",
        )

    return tuple(issues)


def assert_clean(
    spec: ChartSpec, *, values: Sequence[float] | None = None
) -> tuple[LintIssue, ...]:
    """Raise on any error-level finding, and return the warnings."""
    issues = lint(spec, values=values)
    errors = [issue for issue in issues if issue.severity is Severity.ERROR]
    if errors:
        raise ChartLintError(errors)
    return issues


def lint_comparison(first: ChartSpec, second: ChartSpec) -> tuple[LintIssue, ...]:
    """Findings for two charts a reader is expected to compare.

    Two charts of the same measure on different y ranges invite a wrong
    comparison; the rule is that either the domains match or both declare why.
    """
    issues: list[LintIssue] = []
    pairs = [(s.channel.value, s) for s in first.scales]
    second_by_channel = {s.channel.value: s for s in second.scales}
    for channel, scale in pairs:
        other = second_by_channel.get(channel)
        if other is None or scale.domain is None or other.domain is None:
            continue
        if scale.domain == other.domain:
            continue
        declared = any(
            axis.truncation.policy == "explicit_break" and axis.truncation.declared_in_label
            for axis in (*first.axes, *second.axes)
        )
        if not declared:
            issues.append(
                LintIssue(
                    "LINT007",
                    Severity.ERROR,
                    "رسمان لنفس المقياس بمديين مختلفين: المقارنة بالعين غير صحيحة.",
                    "two charts of the same measure use different domains: "
                    "the eye compares them wrongly.",
                    first.chart_id,
                )
            )
    return tuple(issues)


__all__ += ["MIN_CONTRAST"]
