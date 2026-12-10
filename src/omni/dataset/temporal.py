"""«ده عمود تاريخ؟» — سؤال واحد، وجواب واحد في كل البرنامج.

قبل الملف ده كان السؤال بيتسأل في تلات أماكن بتلات طرق: الرسم بيسأل نوع
العمود، طابور المراجعة بيسأل **اسم** العمود، ومصمّم الرسم بيسأل pandas dtype.
فعمود «تاريخ الفاتورة» — أشهر اسم في شغل مكتب محاسبة — كان بيعدّي كنص في
التلاتة: محور «حسب التاريخ» يترتّب بالمبلغ، وفحص «خارج الفترة» يفضل ساكت.

القاعدة هنا: النوع الأول (DATE/TIMESTAMP من قاعدة البيانات)، وإلا القيم —
عمود نصي كل قيمه تواريخ ISO هو عمود تاريخ، لأن ملفات Excel وCSV بتوصل كده.
الأسماء تفضل تلميح في اللي بيستخدمها، مش شرط.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime
from typing import Any, Final

__all__ = [
    "ISO_DATE",
    "is_temporal_column",
    "looks_temporal",
    "temporal_columns",
]

#: تاريخ ISO: `2026-01-05` أو `2026-01-05 10:30` أو `2026-01-05T10:30:15`.
ISO_DATE: Final = re.compile(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?")

#: القيم اللي بتتفحص قبل الحكم: عيّنة كفاية لأن عمود تاريخ بيبان من قيمه.
SAMPLE_ROWS: Final = 50


def _ident(name: str) -> str:
    """Quote one column name the way the query layer does, quotes doubled."""
    return '"' + str(name).replace('"', '""') + '"'


def looks_temporal(values: Iterable[Any]) -> bool:
    """Whether every value is a date, a datetime, or an ISO date written as text.

    Empty values are skipped: a null does not make a date column a text column.
    """
    seen = 0
    for value in values:
        if value is None:
            continue
        if isinstance(value, (date, datetime)):
            seen += 1
            continue
        if isinstance(value, str) and ISO_DATE.fullmatch(value.strip()):
            seen += 1
            continue
        return False
    return seen > 0


def _kinds(run: Callable[[str], Sequence[Sequence[Any]]], source: str) -> dict[str, str]:
    """Every column's database type name, upper-cased."""
    try:
        described = run(f"DESCRIBE SELECT * FROM {source}")  # noqa: S608 - source is the model's own registered view
    except Exception:
        return {}
    return {str(row[0]): str(row[1]).upper() for row in described}


def temporal_columns(run: Callable[[str], Sequence[Sequence[Any]]], source: str) -> set[str]:
    """The columns of ``source`` that hold dates, typed or written as text."""
    kinds = _kinds(run, source)
    dated = {name for name, kind in kinds.items() if kind.startswith(("DATE", "TIMESTAMP"))}
    texts = [name for name, kind in kinds.items() if kind.startswith(("VARCHAR", "TEXT", "STRING"))]
    for name in texts:
        quoted = _ident(name)
        try:
            rows = run(
                f"SELECT DISTINCT CAST({quoted} AS VARCHAR) AS value FROM {source} "  # noqa: S608 - identifier quoted, values bound
                f"WHERE {quoted} IS NOT NULL LIMIT {SAMPLE_ROWS}"
            )
        except Exception:  # noqa: S112 - a column nothing can read is not a date column
            continue
        if looks_temporal(row[0] for row in rows):
            dated.add(name)
    return dated


def is_temporal_column(
    run: Callable[[str], Sequence[Sequence[Any]]],
    source: str,
    column: str,
) -> bool:
    """Whether one column holds dates, by its type and then by its values."""
    kinds = _kinds(run, source)
    kind = kinds.get(column, "")
    if kind.startswith(("DATE", "TIMESTAMP")):
        return True
    if kind and not kind.startswith(("VARCHAR", "TEXT", "STRING")):
        return False
    quoted = _ident(column)
    try:
        rows = run(
            f"SELECT DISTINCT CAST({quoted} AS VARCHAR) AS value FROM {source} "  # noqa: S608 - identifier quoted, values bound
            f"WHERE {quoted} IS NOT NULL LIMIT {SAMPLE_ROWS}"
        )
    except Exception:
        return False
    return looks_temporal(row[0] for row in rows)
