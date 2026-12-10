"""The human-review queue.

A value below the confidence threshold, a value that failed its arithmetic, and a
field that was expected but not found all land here with the page and the box, so
a person can look at the exact spot on the page instead of re-reading the file.
"""

from __future__ import annotations

from omni.extract.models import ExtractedValue, ReviewItem

DEFAULT_THRESHOLD = 0.9
MISSING_CONFIDENCE = 0.0


def build_review_queue(
    values: list[ExtractedValue],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    unverified_numbers: frozenset[tuple[str, int | None]] = frozenset(),
) -> list[ReviewItem]:
    """Everything a human should confirm before the numbers are used."""
    queue: list[ReviewItem] = []
    for value in values:
        if value.value is None:
            queue.append(
                ReviewItem(
                    field=value.field,
                    reason="missing",
                    confidence=MISSING_CONFIDENCE,
                    page=value.page,
                    bbox=value.bbox,
                    value=None,
                )
            )
            continue
        if value.validated is False:
            queue.append(
                ReviewItem(
                    field=value.field,
                    reason="failed_arithmetic",
                    confidence=value.confidence,
                    page=value.page,
                    bbox=value.bbox,
                    candidates=(value.value,),
                    value=value.value,
                )
            )
            continue
        if value.confidence < threshold:
            reason = "low_confidence"
        elif (value.field, value.page) in unverified_numbers:
            reason = "ocr_number_unverified"
        else:
            continue
        queue.append(
            ReviewItem(
                field=value.field,
                reason=reason,
                confidence=value.confidence,
                page=value.page,
                bbox=value.bbox,
                candidates=(value.value,),
                value=value.value,
            )
        )
    return queue


def queue_summary(queue: list[ReviewItem]) -> dict[str, object]:
    """Counts by reason, for the report header."""
    counts: dict[str, int] = {}
    for item in queue:
        counts[item.reason] = counts.get(item.reason, 0) + 1
    return {"total": len(queue), "by_reason": counts}
