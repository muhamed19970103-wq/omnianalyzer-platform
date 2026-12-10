"""Sequence tests: gaps, duplicates, order and prefix consistency in numbering.

A voucher series should run 1, 2, 3 and hold no number twice. This module reads
the numbers out of values that may carry a prefix ("INV-000123"), reports what is
missing as ranges, and names every number that appears more than once.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

_TRAILING = re.compile(r"(\d+)\s*$")
#: Two or more consecutive missing numbers are reported as one range.
MIN_RANGE_LENGTH = 2


@dataclass(frozen=True, slots=True)
class SequenceReport:
    """What a numbered series holds and what it lacks."""

    first: int
    last: int
    expected_count: int
    present: int
    missing: tuple[int, ...] = ()
    missing_ranges: tuple[tuple[int, int], ...] = ()
    duplicates: dict[int, int] = field(default_factory=dict)
    out_of_order: int = 0
    unparsed: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        """True when every number in the range appears exactly once, in order.

        An empty series is not complete: there is nothing there to be complete.
        """
        return (
            bool(self.present)
            and not self.missing
            and not self.duplicates
            and not self.out_of_order
        )

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "first": self.first,
            "last": self.last,
            "expected_count": self.expected_count,
            "present": self.present,
            "missing": list(self.missing),
            "missing_ranges": [list(pair) for pair in self.missing_ranges],
            "duplicates": {str(key): value for key, value in self.duplicates.items()},
            "out_of_order": self.out_of_order,
            "unparsed": list(self.unparsed),
            "complete": self.complete,
        }


def parse_numbers(values: list[Any]) -> tuple[list[int], tuple[str, ...]]:
    """Read the trailing number out of each value, keeping the ones that fail."""
    numbers: list[int] = []
    unparsed: list[str] = []
    for value in values:
        text = str(value).strip()
        if text.isdigit():
            numbers.append(int(text))
            continue
        match = _TRAILING.search(text)
        if match is None:
            unparsed.append(text)
        else:
            numbers.append(int(match.group(1)))
    return numbers, tuple(unparsed)


def analyse_sequence(values: list[Any], *, step: int = 1) -> SequenceReport:
    """Report gaps, duplicates and out-of-order numbers in a series."""
    if step < 1:
        raise ValueError("step must be at least one")
    numbers, unparsed = parse_numbers(values)
    if not numbers:
        return SequenceReport(first=0, last=0, expected_count=0, present=0, unparsed=unparsed)
    first = min(numbers)
    last = max(numbers)
    counts = Counter(numbers)
    expected = set(range(first, last + 1, step))
    missing = tuple(sorted(expected - set(counts)))
    ranges: list[tuple[int, int]] = []
    for number in missing:
        if ranges and number == ranges[-1][1] + step:
            ranges[-1] = (ranges[-1][0], number)
        else:
            ranges.append((number, number))
    ranges = [pair for pair in ranges if pair[1] - pair[0] >= step * (MIN_RANGE_LENGTH - 1)]
    duplicates = {value: count for value, count in sorted(counts.items()) if count > 1}
    out_of_order = sum(1 for index in range(1, len(numbers)) if numbers[index] < numbers[index - 1])
    return SequenceReport(
        first=first,
        last=last,
        expected_count=len(expected),
        present=len(numbers),
        missing=missing,
        missing_ranges=tuple(ranges),
        duplicates=duplicates,
        out_of_order=out_of_order,
        unparsed=unparsed,
    )
