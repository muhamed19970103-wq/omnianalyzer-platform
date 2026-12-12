"""No shipped template puts two cards on the same cells.

The designer lays cards on a twelve-column grid with ``addWidget(card, row,
column, 1, span)`` and honours a saved card's ``row``/``column`` when a design
is loaded, so two cards that claim the same cells are drawn on top of each
other. The check here is an intersection of the rectangles, not a check that a
span is positive: every card in these templates has a valid span.
"""

from __future__ import annotations

from omni.templates.library import _LIBRARY

GRID_COLUMNS = 12


def _cells(card: dict) -> tuple[int, int, int, int]:
    """A card's rectangle on the grid: left, top, right, bottom, in cells."""
    column = int(card.get("column", 0))
    row = int(card.get("row", 0))
    return column, row, column + int(card.get("span", 1)), row + int(card.get("rows", 1))


def _overlaps(left: tuple[int, int, int, int], right: tuple[int, int, int, int]) -> bool:
    lx0, ly0, lx1, ly1 = left
    rx0, ry0, rx1, ry1 = right
    return lx0 < rx1 and rx0 < lx1 and ly0 < ry1 and ry0 < ly1


def test_no_shipped_template_collides() -> None:
    for template in _LIBRARY:
        cards = template.design["cards"]
        for first in range(len(cards)):
            for second in range(first + 1, len(cards)):
                left, right = _cells(cards[first]), _cells(cards[second])
                assert not _overlaps(left, right), (
                    f"{template.template_id}: بطاقة {first + 1} {left} وبطاقة {second + 1} {right} "
                    "على نفس الخلايا — الرسمتين هيتحطوا فوق بعض في المصمم"
                )


def test_no_shipped_template_leaves_the_grid() -> None:
    for template in _LIBRARY:
        for position, card in enumerate(template.design["cards"], start=1):
            _x0, _y0, x1, _y1 = _cells(card)
            assert x1 <= GRID_COLUMNS, (
                f"{template.template_id}: بطاقة {position} بتعدّي {GRID_COLUMNS} عمود"
            )
