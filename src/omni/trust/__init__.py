"""What a number is, where it came from, and how sure the engine is.

Three kinds of number sit side by side on the screen: a fact copied from a
source cell, a number the platform computed, and a suggestion nothing has
confirmed yet. A reader has to tell them apart at a glance, so the vocabulary
lives here as plain data with no Qt, and the interface only paints it.

Nothing in this module invents a confidence score. A value the engine never
scored carries ``Confidence()`` with ``score=None``, and the interface says
"no score" instead of showing a made-up number.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

__all__ = [
    "KIND_LABELS",
    "KIND_TONES",
    "Confidence",
    "Provenance",
    "ValueKind",
    "kind_from_origin",
    "kind_label",
    "kind_tone",
]


class ValueKind(StrEnum):
    """The three honest kinds of number, plus one for "nobody said"."""

    FACT = "fact"
    COMPUTED = "computed"
    SUGGESTION = "suggestion"
    UNKNOWN = "unknown"


#: The word shown for each kind, in the product's language.
KIND_LABELS: dict[ValueKind, str] = {
    ValueKind.FACT: "من المصدر",
    ValueKind.COMPUTED: "محسوب",
    ValueKind.SUGGESTION: "اقتراح",
    ValueKind.UNKNOWN: "غير معروف",
}

#: The design-system tone each kind is painted with.
KIND_TONES: dict[ValueKind, str] = {
    ValueKind.FACT: "info",
    ValueKind.COMPUTED: "neutral",
    ValueKind.SUGGESTION: "warning",
    ValueKind.UNKNOWN: "neutral",
}

#: The score above which a value counts as strong, and the floor for a hint.
HIGH_CONFIDENCE = 0.8
MEDIUM_CONFIDENCE = 0.5

#: The origin words each kind accepts, exactly as producers write them.
_ORIGINS: dict[ValueKind, frozenset[str]] = {
    ValueKind.FACT: frozenset({"source", "cell", "raw", "file", "imported", "extracted"}),
    ValueKind.COMPUTED: frozenset(
        {"computed", "derived", "aggregate", "formula", "calculated", "analysis", "rule"}
    ),
    ValueKind.SUGGESTION: frozenset(
        {"suggestion", "suggested", "candidate", "proposed", "model", "inferred"}
    ),
}


def kind_from_origin(origin: str | None) -> ValueKind:
    """The kind an origin word names, or ``UNKNOWN`` when it names none."""
    if not origin:
        return ValueKind.UNKNOWN
    word = origin.strip().lower()
    for kind, words in _ORIGINS.items():
        if word in words:
            return kind
    return ValueKind.UNKNOWN


def kind_label(kind: ValueKind) -> str:
    """The word the interface shows for a kind."""
    return KIND_LABELS.get(kind, KIND_LABELS[ValueKind.UNKNOWN])


def kind_tone(kind: ValueKind) -> str:
    """The tone the interface paints a kind with."""
    return KIND_TONES.get(kind, KIND_TONES[ValueKind.UNKNOWN])


@dataclass(frozen=True)
class Confidence:
    """An engine's own score for a value, or the absence of one."""

    score: float | None = None
    source: str = ""

    def __post_init__(self) -> None:
        """Refuse a score outside 0..1 rather than paint a wrong colour."""
        if self.score is not None and not 0.0 <= self.score <= 1.0:
            raise ValueError(f"confidence must be between 0 and 1, got {self.score!r}")

    @property
    def has_score(self) -> bool:
        """Whether an engine actually scored this value."""
        return self.score is not None

    @property
    def percent(self) -> str | None:
        """The score as a whole percentage, or ``None`` when there is none."""
        if self.score is None:
            return None
        return f"{round(self.score * 100)}%"

    @property
    def tone(self) -> str:
        """The tone for a real score; empty when nothing was scored."""
        if self.score is None:
            return ""
        if self.score >= HIGH_CONFIDENCE:
            return "success"
        if self.score >= MEDIUM_CONFIDENCE:
            return "warning"
        return "danger"


@dataclass(frozen=True)
class Provenance:
    """Everything the popover shows about one number."""

    kind: ValueKind = ValueKind.UNKNOWN
    source: str = ""
    steps: tuple[str, ...] = ()
    confidence: Confidence = Confidence()
    boxes: tuple[tuple[str, tuple[float, float, float, float]], ...] = ()

    @property
    def has_boxes(self) -> bool:
        """Whether a chart gave the region this number was drawn from."""
        return bool(self.boxes)

    def lines(self) -> tuple[str, ...]:
        """The popover's lines, in order, with nothing invented."""
        out: list[str] = [f"النوع: {kind_label(self.kind)}"]
        out.append(f"المصدر: {self.source}" if self.source else "المصدر: غير مسجَّل")
        for index, step in enumerate(self.steps, start=1):
            out.append(f"{index}. {step}")
        if self.confidence.has_score:
            where = f" ({self.confidence.source})" if self.confidence.source else ""
            out.append(f"درجة الثقة: {self.confidence.percent}{where}")
        else:
            out.append("درجة الثقة: بدون درجة — المحرك لم يعطِ درجة لهذه القيمة")
        if self.has_boxes:
            names = ", ".join(name for name, _box in self.boxes)
            out.append(f"المنطقة على الرسم: {names}")
        return tuple(out)

    def as_dict(self) -> dict[str, Any]:
        """The record as plain data, for a log or a saved report."""
        return {
            "kind": self.kind.value,
            "source": self.source,
            "steps": list(self.steps),
            "confidence": self.confidence.score,
            "confidence_source": self.confidence.source,
            "boxes": [[name, list(box)] for name, box in self.boxes],
        }
