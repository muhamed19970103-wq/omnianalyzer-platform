"""Record linkage with explainable match scores.

A link decision is a sum of per-field comparisons, and every comparison carries
its own reason. The score is normalised to 0..1 by the total weight of the rules,
so a pair that agrees on every field scores 1.0 and the report can say which
fields agreed, which disagreed, and how much each one moved the score.

Blocking comes first: comparing every record against every record is quadratic,
so records are bucketed on a key and only records sharing a bucket are compared.
The key is part of the explanation, because a missed link is usually a blocking
mistake, not a scoring one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from omni.analysis.dedup import jaro_winkler, similarity
from omni.rules.normalize import fold, parse_date_text

Comparison = Literal["exact", "jaro_winkler", "similarity", "numeric", "date"]

#: A field score at or above this counts as agreement in the written explanation.
_AGREED = 0.9
#: A field score below this counts as a difference in the written explanation.
_DISAGREED = 0.5


@dataclass(frozen=True, slots=True)
class FieldRule:
    """How one field is compared, and how much it counts."""

    name: str
    comparison: Comparison
    weight: float = 1.0
    tolerance: float = 0.0

    def __post_init__(self) -> None:
        """Refuse a rule that cannot score anything."""
        if self.weight <= 0:
            raise ValueError("a field rule needs a positive weight")


@dataclass(frozen=True, slots=True)
class FieldScore:
    """One field's comparison of two records."""

    name: str
    comparison: Comparison
    score: float
    weight: float
    left: str
    right: str
    reason: str
    comparable: bool = True

    @property
    def contribution(self) -> float:
        """How much this field adds to the weighted score."""
        return self.score * self.weight

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "name": self.name,
            "comparison": self.comparison,
            "score": round(self.score, 6),
            "weight": self.weight,
            "left": self.left,
            "right": self.right,
            "reason": self.reason,
            "comparable": self.comparable,
            "contribution": round(self.contribution, 6),
        }


@dataclass(frozen=True, slots=True)
class PairMatch:
    """Two records, their score, and the field-by-field reasons for it."""

    left_id: str
    right_id: str
    score: float
    fields: tuple[FieldScore, ...] = ()
    blocking_key: str = ""

    def explain(self) -> str:
        """A sentence a reviewer can read: which fields agreed and which did not."""
        agreed = [f.name for f in self.fields if f.comparable and f.score >= _AGREED]
        disagreed = [f.name for f in self.fields if f.comparable and f.score < _DISAGREED]
        missing = [f.name for f in self.fields if not f.comparable]
        parts = [f"score {self.score:.3f}"]
        if agreed:
            parts.append("agrees on " + ", ".join(agreed))
        if disagreed:
            parts.append("differs on " + ", ".join(disagreed))
        if missing:
            parts.append("missing on " + ", ".join(missing))
        if self.blocking_key:
            parts.append(f"blocked on {self.blocking_key}")
        return "; ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "left_id": self.left_id,
            "right_id": self.right_id,
            "score": round(self.score, 6),
            "blocking_key": self.blocking_key,
            "explanation": self.explain(),
            "fields": [field_score.to_dict() for field_score in self.fields],
        }


@dataclass(frozen=True, slots=True)
class LinkageReport:
    """Every match above the threshold, plus the counts behind them."""

    left_records: int
    right_records: int
    candidate_pairs: int
    matches: tuple[PairMatch, ...] = ()
    blocks: int = 0
    rules: tuple[FieldRule, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "left_records": self.left_records,
            "right_records": self.right_records,
            "blocks": self.blocks,
            "candidate_pairs": self.candidate_pairs,
            "matches": len(self.matches),
            "rules": [
                {"name": rule.name, "comparison": rule.comparison, "weight": rule.weight}
                for rule in self.rules
            ],
            "detail": [match.to_dict() for match in self.matches],
        }


def _as_text(value: Any) -> str:
    """A field value as text, empty for a missing value."""
    if value is None:
        return ""
    return str(value).strip()


def _numeric(left: str, right: str, tolerance: float) -> float:
    """1.0 when two numbers are within tolerance, falling off linearly beyond it."""
    try:
        a = float(left)
        b = float(right)
    except (TypeError, ValueError):
        return 0.0
    gap = abs(a - b)
    if gap == 0:
        return 1.0
    if tolerance <= 0:
        return 0.0
    return max(0.0, 1.0 - gap / (tolerance * 2))


def _date(left: str, right: str) -> float:
    """1.0 for the same calendar date, 0.0 otherwise or when either is unreadable."""
    first = parse_date_text(left)
    second = parse_date_text(right)
    if first.value is None or second.value is None:
        return 0.0
    return 1.0 if first.value == second.value else 0.0


def compare_field(rule: FieldRule, left: Mapping[str, Any], right: Mapping[str, Any]) -> FieldScore:
    """Compare one field of two records, with the reason written out."""
    left_value = _as_text(left.get(rule.name))
    right_value = _as_text(right.get(rule.name))
    if not left_value or not right_value:
        return FieldScore(
            rule.name,
            rule.comparison,
            0.0,
            rule.weight,
            left_value,
            right_value,
            "a value is missing on one side, so this field cannot vote",
            comparable=False,
        )
    folded_left = fold(left_value)
    folded_right = fold(right_value)
    if rule.comparison == "exact":
        score = 1.0 if folded_left == folded_right else 0.0
        reason = "identical after folding" if score else "different after folding"
    elif rule.comparison == "jaro_winkler":
        score = jaro_winkler(folded_left, folded_right)
        reason = f"Jaro-Winkler {score:.3f} on folded text"
    elif rule.comparison == "similarity":
        score = similarity(folded_left, folded_right)
        reason = f"normalised Levenshtein {score:.3f} on folded text"
    elif rule.comparison == "numeric":
        score = _numeric(left_value, right_value, rule.tolerance)
        gap = abs(float(left_value) - float(right_value))
        reason = f"numeric gap {gap:.6g} within tolerance {rule.tolerance:g}"
    else:
        score = _date(left_value, right_value)
        reason = "same calendar date" if score else "different or unreadable date"
    return FieldScore(
        rule.name, rule.comparison, score, rule.weight, left_value, right_value, reason
    )


def compare_pair(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    rules: Sequence[FieldRule],
    *,
    left_id: str = "",
    right_id: str = "",
    blocking_key: str = "",
) -> PairMatch:
    """Score one pair of records across every rule."""
    scores = tuple(compare_field(rule, left, right) for rule in rules)
    voting_weight = sum(item.weight for item in scores if item.comparable)
    score = (
        sum(item.contribution for item in scores if item.comparable) / voting_weight
        if voting_weight
        else 0.0
    )
    return PairMatch(
        left_id=left_id or _as_text(left.get("id")),
        right_id=right_id or _as_text(right.get("id")),
        score=score,
        fields=scores,
        blocking_key=blocking_key,
    )


def blocking_key(record: Mapping[str, Any], fields: Sequence[str], *, length: int = 4) -> str:
    """A bucket key from the leading characters of the given fields."""
    parts = []
    for name in fields:
        value = fold(_as_text(record.get(name)))
        parts.append(value[:length])
    return "|".join(parts)


def link(
    left: Sequence[Mapping[str, Any]],
    right: Sequence[Mapping[str, Any]],
    rules: Sequence[FieldRule],
    *,
    block_on: Sequence[str],
    threshold: float = 0.85,
    block_length: int = 4,
) -> LinkageReport:
    """Match two record sets, comparing only records that share a blocking key."""
    if not block_on:
        raise ValueError("blocking is required: comparing every pair is quadratic")
    buckets: dict[str, list[int]] = {}
    for index, record in enumerate(right):
        buckets.setdefault(blocking_key(record, block_on, length=block_length), []).append(index)
    matches: list[PairMatch] = []
    candidates = 0
    for index, record in enumerate(left):
        key = blocking_key(record, block_on, length=block_length)
        for other in buckets.get(key, []):
            candidates += 1
            pair = compare_pair(
                record,
                right[other],
                rules,
                left_id=_as_text(record.get("id")) or str(index),
                right_id=_as_text(right[other].get("id")) or str(other),
                blocking_key=key,
            )
            if pair.score >= threshold:
                matches.append(pair)
    matches.sort(key=lambda match: -match.score)
    return LinkageReport(
        left_records=len(left),
        right_records=len(right),
        candidate_pairs=candidates,
        matches=tuple(matches),
        blocks=len(buckets),
        rules=tuple(rules),
    )


def evaluate(
    predicted: Iterable[tuple[str, str]], truth: Iterable[tuple[str, str]]
) -> dict[str, float | int]:
    """Precision, recall and F1 of predicted pairs against a known truth set."""
    predicted_set = set(predicted)
    truth_set = set(truth)
    true_positives = len(predicted_set & truth_set)
    precision = true_positives / len(predicted_set) if predicted_set else 0.0
    recall = true_positives / len(truth_set) if truth_set else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "predicted": len(predicted_set),
        "truth": len(truth_set),
        "true_positives": true_positives,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }
