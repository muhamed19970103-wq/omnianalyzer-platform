"""Field and row checks that report, and never repair.

A check here reads rows and returns findings. It does not trim a value, fill a
blank, or drop a duplicate: a repaired value is a value the source never held,
and the reviewer who has to defend the number in an audit needs the source's
value, not the platform's.

The checks are the ones a schema contract states in words: a field is required,
a value matches a pattern, a value is one of a list, a number is inside a range,
a start date is not after an end date, a key is unique, and a set of columns adds
up to the total the row states.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from omni.validation.arithmetic import DEFAULT_TOLERANCE, as_decimal
from omni.validation.findings import Finding, ValidationReport, finding, report

Row = Mapping[str, Any]

#: What counts as an empty value. Zero and False are values, not absences.
EMPTY: tuple[Any, ...] = (None, "")


def _is_empty(value: Any) -> bool:
    return value in EMPTY or (isinstance(value, str) and not value.strip())


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def check_required(
    rows: Iterable[Row], field_name: str, *, subject: str = "table"
) -> list[Finding]:
    """A required field must hold something in every row."""
    found: list[Finding] = []
    for index, row in enumerate(rows):
        if _is_empty(row.get(field_name)):
            found.append(
                finding(
                    "OMNI-VAL-050",
                    subject=f"{subject}[{index}].{field_name}",
                    field=field_name,
                    row=index,
                )
            )
    return found


def check_pattern(
    rows: Iterable[Row], field_name: str, pattern: str, *, subject: str = "table"
) -> list[Finding]:
    """Every non-empty value of the field must match the declared pattern."""
    compiled = re.compile(pattern)
    found: list[Finding] = []
    for index, row in enumerate(rows):
        value = row.get(field_name)
        if _is_empty(value):
            continue
        if compiled.fullmatch(str(value)) is None:
            found.append(
                finding(
                    "OMNI-VAL-053",
                    subject=f"{subject}[{index}].{field_name}",
                    field=field_name,
                    row=index,
                    pattern=pattern,
                    value=value,
                )
            )
    return found


def check_allowed(
    rows: Iterable[Row],
    field_name: str,
    allowed: Sequence[Any],
    *,
    subject: str = "table",
) -> list[Finding]:
    """Every non-empty value must be one of the declared values."""
    permitted = {str(item) for item in allowed}
    found: list[Finding] = []
    for index, row in enumerate(rows):
        value = row.get(field_name)
        if _is_empty(value):
            continue
        if str(value) not in permitted:
            found.append(
                finding(
                    "OMNI-VAL-052",
                    subject=f"{subject}[{index}].{field_name}",
                    field=field_name,
                    row=index,
                    value=value,
                )
            )
    return found


def check_range(
    rows: Iterable[Row],
    field_name: str,
    *,
    low: Any | None = None,
    high: Any | None = None,
    subject: str = "table",
) -> list[Finding]:
    """A numeric or date value must sit inside the declared bounds."""
    found: list[Finding] = []
    for index, row in enumerate(rows):
        value = row.get(field_name)
        if _is_empty(value):
            continue
        inside = True
        if isinstance(value, date) or isinstance(low, date) or isinstance(high, date):
            current = _as_date(value)
            inside = current is not None
            if inside and low is not None:
                inside = current >= _as_date(low)  # type: ignore[operator]
            if inside and high is not None:
                inside = current <= _as_date(high)  # type: ignore[operator]
        else:
            try:
                current_number = as_decimal(value, field_name=field_name)
                if low is not None and current_number < as_decimal(low, field_name="low"):
                    inside = False
                if high is not None and current_number > as_decimal(high, field_name="high"):
                    inside = False
            except Exception:  # a value that is not a number is out of a numeric range
                inside = False
        if not inside:
            found.append(
                finding(
                    "OMNI-VAL-051",
                    subject=f"{subject}[{index}].{field_name}",
                    field=field_name,
                    row=index,
                    value=value,
                    low="" if low is None else low,
                    high="" if high is None else high,
                )
            )
    return found


def check_date_order(
    rows: Iterable[Row],
    start_field: str,
    end_field: str,
    *,
    subject: str = "table",
) -> list[Finding]:
    """A start date must not fall after its end date."""
    found: list[Finding] = []
    for index, row in enumerate(rows):
        start = _as_date(row.get(start_field))
        end = _as_date(row.get(end_field))
        if start is None or end is None:
            continue
        if start > end:
            found.append(
                finding(
                    "OMNI-VAL-055",
                    subject=f"{subject}[{index}].{start_field}",
                    start_field=start_field,
                    end_field=end_field,
                    row=index,
                    start=start.isoformat(),
                    end=end.isoformat(),
                )
            )
    return found


def check_unique(rows: Iterable[Row], field_name: str, *, subject: str = "table") -> list[Finding]:
    """A key may appear once; the finding names every row that repeats it."""
    seen: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        value = row.get(field_name)
        if _is_empty(value):
            continue
        seen.setdefault(str(value), []).append(index)
    found: list[Finding] = []
    for value, positions in seen.items():
        if len(positions) > 1:
            found.append(
                finding(
                    "OMNI-VAL-054",
                    subject=f"{subject}.{field_name}",
                    field=field_name,
                    rows=", ".join(str(item) for item in positions),
                    value=value,
                )
            )
    return found


def check_sum_equals(
    rows: Iterable[Row],
    fields: Sequence[str],
    target: str,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    subject: str = "table",
) -> list[Finding]:
    """The sum of the detail columns must equal the total the row states."""
    found: list[Finding] = []
    for index, row in enumerate(rows):
        values = [row.get(name) for name in fields]
        if any(_is_empty(value) for value in values) or _is_empty(row.get(target)):
            continue
        try:
            pairs = zip(values, fields, strict=True)
            actual = sum(
                (as_decimal(value, field_name=name) for value, name in pairs), Decimal(0)
            )
            expected = as_decimal(row.get(target), field_name=target)
        except (ValueError, InvalidOperation):
            continue
        if abs(actual - expected) > tolerance:
            found.append(
                finding(
                    "OMNI-VAL-056",
                    subject=f"{subject}[{index}]",
                    fields="+".join(fields),
                    actual=actual,
                    target=target,
                    expected=expected,
                )
            )
    return found


@dataclass(frozen=True, slots=True)
class FieldCheck:
    """One declared check, so a table's rules can be data rather than code."""

    kind: str
    field_name: str
    params: Mapping[str, Any] = field(default_factory=dict)


#: The checks this module can run by name.
CHECK_KINDS: tuple[str, ...] = (
    "required",
    "pattern",
    "allowed",
    "range",
    "date_order",
    "unique",
    "sum_equals",
)


def validate_rows(
    rows: Sequence[Row],
    checks: Iterable[FieldCheck],
    *,
    subject: str = "table",
) -> ValidationReport:
    """Run every declared check over the rows and collect one report."""
    found: list[Finding] = []
    for check in checks:
        if check.kind == "required":
            found.extend(check_required(rows, check.field_name, subject=subject))
        elif check.kind == "pattern":
            found.extend(
                check_pattern(rows, check.field_name, str(check.params["pattern"]), subject=subject)
            )
        elif check.kind == "allowed":
            found.extend(
                check_allowed(rows, check.field_name, check.params["allowed"], subject=subject)
            )
        elif check.kind == "range":
            found.extend(
                check_range(
                    rows,
                    check.field_name,
                    low=check.params.get("low"),
                    high=check.params.get("high"),
                    subject=subject,
                )
            )
        elif check.kind == "date_order":
            found.extend(
                check_date_order(
                    rows,
                    check.field_name,
                    str(check.params["end_field"]),
                    subject=subject,
                )
            )
        elif check.kind == "unique":
            found.extend(check_unique(rows, check.field_name, subject=subject))
        elif check.kind == "sum_equals":
            found.extend(
                check_sum_equals(
                    rows,
                    check.params["fields"],
                    str(check.params["target"]),
                    subject=subject,
                )
            )
        else:
            raise ValueError(
                f"unknown check kind {check.kind!r}; declared kinds are {', '.join(CHECK_KINDS)}"
            )
    return report(subject, *found)
