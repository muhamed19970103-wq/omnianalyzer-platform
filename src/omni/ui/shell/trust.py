"""The trust widgets: what a number is, where it came from, how sure we are.

The vocabulary itself lives in :mod:`omni.trust`, below the interface, so the
rule for fact / computed / suggestion is not written twice. These widgets only
paint it: a pill for the kind, a badge for the engine's own score, and a
popover that lists the source and the steps that produced the number.

A value the engine never scored shows "بدون درجة ثقة". Nothing here fills that
gap with a number of its own.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.trust import Confidence, Provenance, ValueKind, kind_label, kind_tone
from omni.ui.components import Badge, Card
from omni.ui.components.base import TokenWidget

#: What a value with no engine score says about itself.
NO_SCORE_TEXT = t("shell.trust.no_score")

#: What the legend says about each kind.
KIND_NOTES: dict[ValueKind, str] = {
    ValueKind.FACT: t("shell.trust.note_fact"),
    ValueKind.COMPUTED: t("shell.trust.note_computed"),
    ValueKind.SUGGESTION: t("shell.trust.note_suggestion"),
    ValueKind.UNKNOWN: t("shell.trust.note_unknown"),
}


class KindPill(Badge):
    """A short pill naming what kind of number this is."""

    def __init__(self, kind: ValueKind = ValueKind.UNKNOWN, parent: QWidget | None = None) -> None:
        """Build the pill for one kind."""
        super().__init__(kind_label(kind), tone=kind_tone(kind), parent=parent)
        self._kind = kind

    def set_kind(self, kind: ValueKind) -> None:
        """Repaint the pill for another kind."""
        self._kind = kind
        self.setText(kind_label(kind))
        self.setProperty("tone", kind_tone(kind))
        self.setAccessibleName(kind_label(kind))
        self.style().unpolish(self)
        self.style().polish(self)

    @property
    def kind(self) -> ValueKind:
        """Which kind the pill is showing."""
        return self._kind


class ConfidenceBadge(Badge):
    """The engine's own score, or an explicit "no score" when there is none."""

    def __init__(self, confidence: Confidence | None = None, parent: QWidget | None = None) -> None:
        """Build the badge from a real score or from its absence."""
        self._confidence = confidence or Confidence()
        super().__init__(self._text(), tone=self._tone(), parent=parent)
        self._refresh()

    def _text(self) -> str:
        """The words for the current score."""
        if not self._confidence.has_score:
            return NO_SCORE_TEXT
        return t("shell.trust.score", score=self._confidence.percent)

    def _tone(self) -> str:
        """The tone for the current score, neutral when there is none."""
        return self._confidence.tone or "neutral"

    def _refresh(self) -> None:
        """Apply the words, the tone and the tooltip of the current score."""
        self.setText(self._text())
        self.setProperty("tone", self._tone())
        self.setAccessibleName(self._text())
        if self._confidence.has_score:
            where = self._confidence.source or t("shell.trust.engine")
            self.setToolTip(t("shell.trust.score_of", maximum=where))
        else:
            self.setToolTip(t("shell.trust.no_engine_score"))
        self.style().unpolish(self)
        self.style().polish(self)

    def set_confidence(self, confidence: Confidence | None) -> None:
        """Show another score, or another absence of one."""
        self._confidence = confidence or Confidence()
        self._refresh()

    @property
    def confidence(self) -> Confidence:
        """The score the badge is showing."""
        return self._confidence


class ProvenancePopover(Card):
    """The panel behind a number: its kind, its source, its steps, its score."""

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Build an empty popover with its fixed furniture."""
        super().__init__(t("shell.common.source_of_number"), theme_name, parent)
        self.setObjectName("provenancePopover")
        self.kind_pill = KindPill(ValueKind.UNKNOWN, self)
        self.confidence = ConfidenceBadge(None, self)
        self.source_label = QLabel("", self)
        self.source_label.setObjectName("provenanceSource")
        self.source_label.setWordWrap(True)
        self.steps_label = QLabel("", self)
        self.steps_label.setObjectName("provenanceSteps")
        self.steps_label.setWordWrap(True)
        self.add(self.kind_pill)
        self.add(self.confidence)
        self.add(self.source_label)
        self.add(self.steps_label)
        self.setAccessibleName(t("shell.common.source_of_number"))
        self.show_provenance(Provenance())

    def show_provenance(self, provenance: Provenance) -> int:
        """Show one record and say how many lines it put on screen."""
        self.kind_pill.set_kind(provenance.kind)
        self.confidence.set_confidence(provenance.confidence)
        nothing_chosen = not provenance.source and provenance.kind is ValueKind.UNKNOWN
        self.kind_pill.setVisible(not nothing_chosen)
        self.confidence.setVisible(not nothing_chosen)
        self.source_label.setText(
            t("shell.trust.source", name=provenance.source)
            if provenance.source
            else t("shell.trust.source_unrecorded")
        )
        steps = "\n".join(f"{index}. {step}" for index, step in enumerate(provenance.steps, 1))
        self.steps_label.setText(steps)
        self.steps_label.setVisible(bool(steps))
        self._provenance = provenance
        return len(provenance.lines())

    @property
    def provenance(self) -> Provenance:
        """The record on screen."""
        return self._provenance


class TrustLegend(TokenWidget):
    """The three kinds, explained once, in the product's own words."""

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Build one row per kind with its pill and its note."""
        super().__init__(theme_name, parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.rows: dict[ValueKind, tuple[KindPill, QLabel]] = {}
        for kind in (ValueKind.FACT, ValueKind.COMPUTED, ValueKind.SUGGESTION, ValueKind.UNKNOWN):
            pill = KindPill(kind, self)
            note = QLabel(KIND_NOTES[kind], self)
            note.setWordWrap(True)
            note.setObjectName("trustNote")
            layout.addWidget(pill, 0, Qt.AlignmentFlag.AlignLeft)
            layout.addWidget(note)
            self.rows[kind] = (pill, note)
        self.setAccessibleName(t("shell.trust.legend_title"))
