"""How a column name gets into SQL: quoted, with the quote character doubled.

A real file names its columns in Arabic, with spaces, brackets and dots («طبقة نص»,
«المبلغ (ج.م)»), and a header may contain a double quote. Building the statement as
``f'SELECT "{column}"'`` puts the name between two quotes without escaping it, so a
header that carries a quote ends the identifier and whatever follows it is SQL. This
module is the one place that answers the question, and every caller that has a name
from a file goes through it.
"""

from __future__ import annotations

__all__ = ["quote_name"]


def quote_name(name: object) -> str:
    """One column or view name as a SQL identifier, always quoted, never breakable.

    Always quoted, unlike the viz helper that leaves a plain name bare: a name from
    a file has no reason to be unquoted, and one rule is easier to check than two.
    """
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError(f"{name!r} is not a column name")
    return '"' + name.replace('"', '""') + '"'
