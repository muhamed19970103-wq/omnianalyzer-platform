"""Sensor time-series cleaning, with every step counted.

Cleaning is a list of declared steps, applied in order, each reporting how many
rows it changed and why: duplicates by timestamp, gaps beyond a declared
interval, flat-lined stretches, out-of-range values, and outliers by a stated
rule. Nothing is dropped silently: every removed or flagged row is in the
report with the reason that touched it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

__all__ = ["CleanReport", "clean"]


@dataclass(frozen=True)
class CleanReport:
    """The cleaned series and what each step did to it."""

    kept: tuple[tuple[datetime, Decimal], ...]
    steps: tuple[dict[str, Any], ...]
    flags: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "kept_count": len(self.kept),
            "steps": [dict(step) for step in self.steps],
            "flags": [dict(flag) for flag in self.flags],
            "kept": [{"at": at.isoformat(), "value": str(value)} for at, value in self.kept],
        }


def _dec(value: object, name: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ValueError(f"{name} is a float; pass a str or Decimal")  # noqa: TRY004 - one error type for bad amounts
    return Decimal(str(value))


def _at(value: object, name: str) -> datetime:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"{name} is not an ISO timestamp: {value!r}") from exc


def clean(  # noqa: PLR0912, PLR0915 - one block per declared cleaning step
    rows: Iterable[Mapping[str, Any]],
    *,
    max_gap: timedelta | None = None,
    min_value: str | Decimal | None = None,
    max_value: str | Decimal | None = None,
    flat_run: int = 0,
    outlier_sigma: str | Decimal | None = None,
) -> CleanReport:
    """Clean a series and report what each declared step changed.

    Rows are ``{"at": iso timestamp, "value": number}``. Duplicate timestamps
    keep the first row and flag the rest; a gap longer than ``max_gap`` is
    flagged but not filled, because filling invents data; a flat run of at
    least ``flat_run`` identical readings is flagged; out-of-range values are
    removed; outliers beyond ``outlier_sigma`` standard deviations from the
    mean are flagged, not removed, because a sensor spike can be the signal.
    """
    parsed: list[tuple[datetime, Decimal]] = []
    for index, row in enumerate(rows):
        if "at" not in row or "value" not in row:
            raise ValueError(f"row {index} needs both 'at' and 'value'")
        parsed.append((_at(row["at"], f"at[{index}]"), _dec(row["value"], f"value[{index}]")))
    if not parsed:
        raise ValueError("no rows to clean")

    flags: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []

    # 1. duplicates by timestamp
    seen: dict[datetime, int] = {}
    deduped: list[tuple[datetime, Decimal]] = []
    duplicates = 0
    for at, value in parsed:
        if at in seen:
            duplicates += 1
            flags.append({"step": "duplicate_timestamp", "at": at.isoformat(), "value": str(value)})
            continue
        seen[at] = len(deduped)
        deduped.append((at, value))
    steps.append({"step": "duplicate_timestamp", "changed": duplicates})

    deduped.sort(key=lambda item: item[0])

    # 2. gaps
    gaps = 0
    if max_gap is not None:
        for (before_at, _), (after_at, _) in pairwise(deduped):
            if after_at - before_at > max_gap:
                gaps += 1
                flags.append(
                    {
                        "step": "gap",
                        "from": before_at.isoformat(),
                        "to": after_at.isoformat(),
                        "seconds": (after_at - before_at).total_seconds(),
                    }
                )
    steps.append(
        {
            "step": "gap",
            "changed": gaps,
            "max_gap_seconds": max_gap.total_seconds() if max_gap else None,
        }
    )

    # 3. out of range (removed)
    in_range: list[tuple[datetime, Decimal]] = []
    out_of_range = 0
    low = _dec(min_value, "min_value") if min_value is not None else None
    high = _dec(max_value, "max_value") if max_value is not None else None
    for at, value in deduped:
        if (low is not None and value < low) or (high is not None and value > high):
            out_of_range += 1
            flags.append({"step": "out_of_range", "at": at.isoformat(), "value": str(value)})
            continue
        in_range.append((at, value))
    steps.append({"step": "out_of_range", "changed": out_of_range})

    # 4. flat runs (flagged)
    flats = 0
    if flat_run > 1 and in_range:
        run_start = 0
        for index in range(1, len(in_range) + 1):
            if index == len(in_range) or in_range[index][1] != in_range[run_start][1]:
                length = index - run_start
                if length >= flat_run:
                    flats += 1
                    flags.append(
                        {
                            "step": "flat_run",
                            "at": in_range[run_start][0].isoformat(),
                            "length": length,
                            "value": str(in_range[run_start][1]),
                        }
                    )
                run_start = index
    steps.append({"step": "flat_run", "changed": flats})

    # 5. outliers (flagged, not removed)
    outliers = 0
    if outlier_sigma is not None and len(in_range) > 1:
        values = [value for _, value in in_range]
        mean = sum(values, Decimal("0")) / Decimal(len(values))
        variance = sum(((value - mean) ** 2 for value in values), Decimal("0")) / Decimal(
            len(values)
        )
        sd = variance.sqrt()
        limit = _dec(outlier_sigma, "outlier_sigma") * sd
        for at, value in in_range:
            if sd > 0 and abs(value - mean) > limit:
                outliers += 1
                flags.append(
                    {
                        "step": "outlier",
                        "at": at.isoformat(),
                        "value": str(value),
                        "mean": str(mean),
                        "sigma": str(sd),
                    }
                )
    steps.append({"step": "outlier", "changed": outliers})

    return CleanReport(kept=tuple(in_range), steps=tuple(steps), flags=tuple(flags))
