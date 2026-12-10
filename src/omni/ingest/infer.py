"""Type inference with an explicit confidence.

The rule is deliberately conservative: a column is called numeric only when at
least 95% of the sampled cells parse as numbers under the chosen locale, and the
confidence reported to the user is the measured ratio, shrunk when the sample is
small. A column that fails the threshold stays text, which is the safe default:
text never silently rounds a money amount.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final

import pyarrow as pa

from omni.core.codes import keeps_leading_zeros
from omni.ingest.locale import (
    LocaleProfile,
    detect_locale,
    parse_boolean,
    parse_number,
    parse_temporal,
)
from omni.ingest.models import ColumnKind, ColumnProfile

NUMERIC_THRESHOLD: Final[float] = 0.95
CONFIDENCE_SMOOTHING: Final[float] = 2.0
DECIMAL_PRECISION: Final[int] = 18
DECIMAL_SCALE: Final[int] = 6
DECIMAL_TYPE: Final[pa.DataType] = pa.decimal128(DECIMAL_PRECISION, DECIMAL_SCALE)
QUANTUM: Final[Decimal] = Decimal(1).scaleb(-DECIMAL_SCALE)


def _sample(values: Sequence[Any], sample: int) -> list[str]:
    texts = ["" if value is None else str(value) for value in values]
    non_empty = [text for text in texts if text.strip()]
    return non_empty[:sample]


def infer_column(
    name: str,
    values: Sequence[Any],
    *,
    locale: LocaleProfile | None = None,
    sample: int = 200,
) -> ColumnProfile:
    """Infer the kind of a column and how sure we are."""
    sample_values = _sample(values, sample)
    if not sample_values:
        return ColumnProfile(
            name=name, kind=ColumnKind.EMPTY, confidence=1.0, sampled=0, matched=0, locale="none"
        )
    profile = locale or detect_locale(sample_values)[0]
    total = len(sample_values)
    # Smoothing rather than a hard cut: three matching cells are real evidence but
    # not the same evidence as two hundred, so confidence rises with the sample
    # and never quite reaches 1.0 on a handful of rows.
    factor = total / (total + CONFIDENCE_SMOOTHING)

    if keeps_leading_zeros(sample_values):
        # Same rule as the loader: a zero-padded integer is a code, and a code column stays
        # text so ``0010`` is not merged into ``10``.
        return ColumnProfile(
            name=name,
            kind=ColumnKind.TEXT,
            confidence=factor,
            sampled=total,
            matched=total,
            locale=profile.name,
            examples=tuple(sample_values[:3]),
        )

    numbers = [parse_number(value, profile) for value in sample_values]
    numeric_hits = sum(1 for number in numbers if number is not None)
    if numeric_hits / total >= NUMERIC_THRESHOLD:
        all_integers = all(
            number is not None and number == number.to_integral_value() for number in numbers
        )
        kind = ColumnKind.INTEGER if all_integers else ColumnKind.DECIMAL
        return ColumnProfile(
            name=name,
            kind=kind,
            confidence=(numeric_hits / total) * factor,
            sampled=total,
            matched=numeric_hits,
            locale=profile.name,
            examples=tuple(sample_values[:3]),
        )

    datetimes = [parse_temporal(value, profile) for value in sample_values]
    datetime_hits = sum(1 for value in datetimes if value is not None)
    if datetime_hits / total >= NUMERIC_THRESHOLD:
        has_time = any(isinstance(value, datetime) for value in datetimes)
        return ColumnProfile(
            name=name,
            kind=ColumnKind.DATETIME if has_time else ColumnKind.DATE,
            confidence=(datetime_hits / total) * factor,
            sampled=total,
            matched=datetime_hits,
            locale=profile.name,
            examples=tuple(sample_values[:3]),
        )

    booleans = [parse_boolean(value) for value in sample_values]
    boolean_hits = sum(1 for value in booleans if value is not None)
    if boolean_hits / total >= NUMERIC_THRESHOLD:
        return ColumnProfile(
            name=name,
            kind=ColumnKind.BOOLEAN,
            confidence=(boolean_hits / total) * factor,
            sampled=total,
            matched=boolean_hits,
            locale=profile.name,
            examples=tuple(sample_values[:3]),
        )

    return ColumnProfile(
        name=name,
        kind=ColumnKind.TEXT,
        confidence=factor,
        sampled=total,
        matched=total,
        locale=profile.name,
        examples=tuple(sample_values[:3]),
    )


def build_array(values: Sequence[Any], profile: ColumnProfile, locale: LocaleProfile) -> pa.Array:
    """Convert raw cells into an Arrow array of the inferred kind."""
    if profile.kind is ColumnKind.INTEGER:
        integers: list[int | None] = []
        for value in values:
            number = parse_number("" if value is None else str(value), locale)
            integers.append(int(number) if number is not None else None)
        return pa.array(integers, type=pa.int64())
    if profile.kind is ColumnKind.DECIMAL:
        decimals: list[Decimal | None] = []
        for value in values:
            number = parse_number("" if value is None else str(value), locale)
            decimals.append(number.quantize(QUANTUM) if number is not None else None)
        return pa.array(decimals, type=DECIMAL_TYPE)
    if profile.kind is ColumnKind.DATE:
        dates: list[date | None] = []
        for value in values:
            parsed = parse_temporal("" if value is None else str(value), locale)
            dates.append(parsed.date() if isinstance(parsed, datetime) else parsed)
        return pa.array(dates, type=pa.date32())
    if profile.kind is ColumnKind.DATETIME:
        stamps: list[datetime | None] = []
        for value in values:
            parsed = parse_temporal("" if value is None else str(value), locale)
            if isinstance(parsed, datetime):
                stamps.append(parsed)
            elif isinstance(parsed, date):
                stamps.append(datetime(parsed.year, parsed.month, parsed.day))
            else:
                stamps.append(None)
        return pa.array(stamps, type=pa.timestamp("us"))
    if profile.kind is ColumnKind.BOOLEAN:
        return pa.array(
            [parse_boolean("" if value is None else str(value)) for value in values],
            type=pa.bool_(),
        )
    return pa.array([None if value is None else str(value) for value in values], type=pa.string())


def infer_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    locale: LocaleProfile | None = None,
) -> tuple[list[ColumnProfile], pa.Table]:
    """Infer every column and build the Arrow table."""
    columns: list[list[Any]] = [[] for _ in headers]
    for row in rows:
        for index in range(len(headers)):
            columns[index].append(row[index] if index < len(row) else None)
    profiles = [
        infer_column(name, column, locale=locale)
        for name, column in zip(headers, columns, strict=True)
    ]
    arrays = []
    for profile, column in zip(profiles, columns, strict=True):
        if locale is not None:
            used = locale
        else:
            used = detect_locale([str(value) for value in column if value is not None])[0]
        arrays.append(build_array(column, profile, used))
    return profiles, pa.Table.from_arrays(arrays, names=list(headers))
