"""One chart, one legible axis: the category cap, and what it tells the reader.

A column chart over a column of document numbers has as many categories as the
ledger has documents. Drawing fifty thousand bars is not a slow chart, it is a
hung application, and drawing the first thirty while hiding the rest would be a
lie told by a picture. So the cap keeps the largest categories, folds the rest
into one row named "الباقي", and records the real totals so the reader is told
what was folded and what the whole thing came to.

Nothing here draws anything and nothing here imports Qt: it answers one question
about a frame, and the renderer and the screen both read the same answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

import pandas as pd

__all__ = ["MAX_CATEGORIES", "OTHER_LABEL", "CategoryCap", "cap_categories", "other_label"]

#: How many categories a single chart draws before the rest are folded.
MAX_CATEGORIES: Final = 30

#: The row that carries everything beyond the cap. It says so in Arabic, and it
#: carries the count of what it stands for: a bar named only "the rest" reads as
#: one category, which is the one thing it is not.
OTHER_LABEL: Final = "الباقي"


def other_label(hidden: int) -> str:
    """The name of the folded row, with how many categories it stands for."""
    return f"{OTHER_LABEL} ({hidden:,} فئة)"


@dataclass(frozen=True)
class CategoryCap:
    """What a chart drew, and what the reader has to be told about it."""

    applied: bool = False
    drawn: int = 0
    hidden: int = 0
    total_categories: int = 0
    total_value: float = 0.0
    other_value: float = 0.0
    limit: int = MAX_CATEGORIES

    def as_payload(self) -> dict[str, Any]:
        """The cap as plain data, ready for a caption, a test or a log."""
        return {
            "applied": self.applied,
            "drawn": self.drawn,
            "hidden": self.hidden,
            "total_categories": self.total_categories,
            "total_value": self.total_value,
            "other_value": self.other_value,
            "limit": self.limit,
        }


def cap_categories(
    frame: Any,
    x_field: str,
    y_field: str,
    *,
    limit: int = MAX_CATEGORIES,
) -> tuple[Any, CategoryCap]:
    """Keep the largest ``limit`` categories and fold the rest into one row.

    The folded row carries the sum of everything it stands for, so the total the
    reader sees is the real total, and the returned :class:`CategoryCap` carries
    the real number of categories so the screen can say how many were folded.
    """
    total_categories = len(frame)
    total_value = float(pd.to_numeric(frame[y_field], errors="coerce").fillna(0.0).sum())
    if total_categories <= limit + 1:
        return frame, CategoryCap(
            drawn=total_categories,
            total_categories=total_categories,
            total_value=total_value,
            limit=limit,
        )
    ordered = frame.assign(
        __value=pd.to_numeric(frame[y_field], errors="coerce").fillna(0.0)
    ).sort_values("__value", ascending=False, kind="stable")
    kept = ordered.head(limit).drop(columns=["__value"])
    other_value = float(ordered["__value"].iloc[limit:].sum())
    other: dict[str, Any] = dict.fromkeys(frame.columns, 0)
    other[x_field] = other_label(total_categories - limit)
    other[y_field] = other_value
    capped = pd.concat([kept, pd.DataFrame([other])], ignore_index=True)
    return capped, CategoryCap(
        applied=True,
        drawn=len(capped),
        hidden=total_categories - limit,
        total_categories=total_categories,
        total_value=total_value,
        other_value=other_value,
        limit=limit,
    )
