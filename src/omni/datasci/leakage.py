"""Leakage checks: the ways a model learns something it will not have later.

Each check answers one question with a finding that names the column and the
evidence: is the target among the features, is a feature a copy of the target
or a monotone proxy of it, was a feature observed after the label was fixed,
does the same key appear in train and test, is a column constant, is a column
an identifier. Nothing is dropped; the caller decides what to do with a
finding, and the severity says how certain the break is.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

__all__ = ["SEVERITIES", "Finding", "check"]

SEVERITIES: tuple[str, ...] = ("critical", "warning")


class LeakageError(ValueError):
    """A check could not be run on the inputs given."""


@dataclass(frozen=True)
class Finding:
    """One suspected leak, with the column and the evidence for it."""

    code: str
    severity: str
    column: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "code": self.code,
            "severity": self.severity,
            "column": self.column,
            "detail": self.detail,
        }


def _numbers(values: Sequence[object]) -> list[Decimal]:
    """Read a column as Decimals, refusing a value that is not a number."""
    out: list[Decimal] = []
    for value in values:
        if isinstance(value, Decimal):
            out.append(value)
        elif isinstance(value, float):
            raise LeakageError("a float column value is refused; pass str or Decimal")
        else:
            try:
                out.append(Decimal(str(value)))
            except Exception as exc:
                raise LeakageError(f"{value!r} is not a number") from exc
    return out


def _ranks(values: Sequence[Decimal]) -> list[Decimal]:
    """Average ranks, so ties share a rank and the order is exact."""
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [Decimal("0")] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        shared = (Decimal(position + 1) + Decimal(end + 1)) / Decimal("2")
        for slot in range(position, end + 1):
            ranks[order[slot]] = shared
        position = end + 1
    return ranks


def check(
    *,
    features: Sequence[str],
    target: str,
    values: Mapping[str, Sequence[object]] | None = None,
    observed_at: Mapping[str, datetime | None] | None = None,
    label_cutoff: datetime | None = None,
    train_keys: Iterable[str] | None = None,
    test_keys: Iterable[str] | None = None,
) -> tuple[Finding, ...]:
    """Run every check the evidence allows and return the findings.

    A check whose evidence was not supplied does not run, so a caller that
    passes only feature names still learns about the target and the ids.
    """
    if not features:
        raise LeakageError("no features to check")
    findings: list[Finding] = []
    if target in features:
        findings.append(
            Finding(
                code="target_in_features",
                severity="critical",
                column=target,
                detail="the target is also a feature",
            )
        )
    for name in features:
        lowered = name.lower()
        if lowered == "id" or lowered.endswith("_id"):
            findings.append(
                Finding(
                    code="identifier_column",
                    severity="warning",
                    column=name,
                    detail="an identifier can memorize rows instead of explaining them",
                )
            )
    if observed_at is not None and label_cutoff is not None:
        for name in features:
            moment = observed_at.get(name)
            if moment is not None and moment > label_cutoff:
                findings.append(
                    Finding(
                        code="observed_after_label",
                        severity="critical",
                        column=name,
                        detail=(
                            f"observed at {moment.isoformat()} but the label is fixed at "
                            f"{label_cutoff.isoformat()}"
                        ),
                    )
                )
    if train_keys is not None and test_keys is not None:
        train = set(train_keys)
        test = set(test_keys)
        shared = sorted(train & test)
        if shared:
            findings.append(
                Finding(
                    code="train_test_overlap",
                    severity="critical",
                    column="key",
                    detail=f"{len(shared)} keys appear on both sides, first {shared[0]!r}",
                )
            )
    if values is not None:
        findings.extend(_value_findings(features, target, values))
    return tuple(findings)


def _value_findings(
    features: Sequence[str], target: str, values: Mapping[str, Sequence[object]]
) -> list[Finding]:
    """The checks that need the column values themselves."""
    findings: list[Finding] = []
    for name in features:
        if name not in values:
            continue
        column = list(values[name])
        if len(set(map(repr, column))) == 1:
            findings.append(
                Finding(
                    code="constant_column",
                    severity="warning",
                    column=name,
                    detail="one distinct value in the whole column",
                )
            )
        if target not in values or name == target:
            continue
        label = list(values[target])
        if len(column) != len(label):
            raise LeakageError(f"column {name!r} and the target differ in length")
        if [repr(value) for value in column] == [repr(value) for value in label]:
            findings.append(
                Finding(
                    code="copy_of_target",
                    severity="critical",
                    column=name,
                    detail="the column repeats the target exactly",
                )
            )
            continue
        try:
            feature_ranks = _ranks(_numbers(column))
            target_ranks = _ranks(_numbers(label))
        except LeakageError:
            continue
        if feature_ranks == target_ranks:
            findings.append(
                Finding(
                    code="monotone_proxy_of_target",
                    severity="critical",
                    column=name,
                    detail="the column orders the rows exactly as the target does",
                )
            )
    return findings
