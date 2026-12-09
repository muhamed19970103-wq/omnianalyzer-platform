"""The confidence gate: a value under the threshold goes to a person, not into a total.

The platform's seventh correctness guarantee is honest uncertainty: an OCR
reading, a heuristic match or an inferred type carries a confidence, and a
low-confidence value is flagged for review, never silently accepted. The
extraction layer already builds a review queue; this module is the rule that
decides what reaches it, in one place, with the threshold stated and the missing
score treated as the worst score rather than the best.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from omni.validation.findings import ValidationReport, finding, report

#: The threshold the extraction review queue already uses, kept identical so a
#: value cannot be acceptable in one layer and suspect in the other.
DEFAULT_THRESHOLD: Final[float] = 0.9


@dataclass(frozen=True, slots=True)
class Decision:
    """What the gate decided about one value."""

    accepted: bool
    review: bool
    code: str | None = None
    reason_ar: str = ""


class ConfidenceGate:
    """Decide whether a value may be used or must be reviewed first."""

    def __init__(self, threshold: float = DEFAULT_THRESHOLD) -> None:
        """Fix the threshold, refusing a value that is not a probability."""
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"a confidence threshold is between 0 and 1, got {threshold!r}")
        self._threshold = threshold

    @property
    def threshold(self) -> float:
        """The threshold this gate applies."""
        return self._threshold

    def decide(self, *, field_name: str, confidence: float | None) -> Decision:
        """Accept, or send to review, with the reason in Arabic."""
        if confidence is None:
            return Decision(
                accepted=False,
                review=True,
                code="OMNI-VAL-058",
                reason_ar=f"الحقل «{field_name}» بلا درجة ثقة، فذهب إلى المراجعة.",
            )
        if not 0.0 <= confidence <= 1.0:
            raise ValueError(f"a confidence is between 0 and 1, got {confidence!r}")
        if confidence < self._threshold:
            return Decision(
                accepted=False,
                review=True,
                code="OMNI-VAL-057",
                reason_ar=(
                    f"الحقل «{field_name}» بثقة {confidence} وهي تحت الحد {self._threshold}، "
                    "فذهب إلى المراجعة."
                ),
            )
        return Decision(accepted=True, review=False)

    def check(self, *, field_name: str, confidence: float | None) -> ValidationReport:
        """The same decision as a report, so it can join a run's findings."""
        decision = self.decide(field_name=field_name, confidence=confidence)
        if decision.accepted:
            return report(field_name)
        if confidence is None:
            item = finding("OMNI-VAL-058", subject=field_name, field=field_name)
        else:
            item = finding(
                "OMNI-VAL-057",
                subject=field_name,
                field=field_name,
                confidence=confidence,
                threshold=self._threshold,
            )
        return report(field_name, item)

    def check_many(
        self, values: dict[str, float | None], *, subject: str = "values"
    ) -> ValidationReport:
        """Gate a batch of named values and return one report."""
        findings = []
        for field_name, confidence in values.items():
            single = self.check(field_name=field_name, confidence=confidence)
            findings.extend(single.findings)
        return report(subject, *findings)
