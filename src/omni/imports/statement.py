"""كشف البنك كجدول: من كائن `Statement` لصفوف يقدر المشروع يفتحها.

القارئ (`omni.readers.bank`) بيرجّع كائنات، والمشروع كله بيشتغل على جداول،
والحلقة اللي بينهم كانت ناقصة — مكتبة بنك كاملة مالهاش طريق للشاشة. الملف ده
هو الحلقة: صفوف بعمودين منفصلين للمدين والدائن، لأن دي طريقة المراجعين،
وبصفّين للرصيد الافتتاحي والختامي عشان `fiscal.bank` يعرفهم.

كل رقم هنا `Decimal` جاي من القارئ، ومفيش نص بيتحوّل لرقم في الطبقة دي.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.readers.bank import Statement, detect_statement_format, read_statement_file

__all__ = [
    "CLOSING_DESCRIPTION",
    "OPENING_DESCRIPTION",
    "STATEMENT_COLUMNS",
    "STATEMENT_FIELDS",
    "read_statement_table",
    "statement_rows",
]

#: أعمدة الجدول اللي بيتحفظ في المشروع. الأسماء عربية زي باقي جداول الاستيراد،
#: و`fiscal.bank.parse_statement_rows` بيقراها.
STATEMENT_COLUMNS: tuple[str, ...] = (
    "التاريخ",
    "تاريخ القيمة",
    "المرجع",
    "مدين",
    "دائن",
    "البيان",
    "الطرف الآخر",
    "الرصيد",
    "العملة",
)

#: اسم العمود في `STATEMENT_COLUMNS` لكل حقل بنعرضه، بمفتاح الحقل اللي هو آخر
#: جزء من مفتاح الكتالوج `shell.bank.columns.<field>`. الأسماء هنا عربية لأنها
#: عقد بيانات مع `fiscal.bank`، والشاشة بتشوف الحقل بس ومش بتكتب عربي.
STATEMENT_FIELDS: dict[str, str] = {
    "date": "التاريخ",
    "reference": "المرجع",
    "debit": "مدين",
    "credit": "دائن",
    "description": "البيان",
    "balance": "الرصيد",
}

OPENING_DESCRIPTION = "رصيد افتتاحي"
CLOSING_DESCRIPTION = "رصيد ختامي"


def _row(
    *,
    day: str,
    reference: str | None,
    debit: Decimal | None,
    credit: Decimal | None,
    description: str | None,
    counterparty: str | None,
    balance: Decimal | None,
    currency: str | None,
    value_date: str | None = None,
) -> tuple[Any, ...]:
    """صف واحد بالترتيب اللي في `STATEMENT_COLUMNS`."""
    return (
        day,
        value_date or day,
        reference or "",
        debit,
        credit,
        description or "",
        counterparty or "",
        balance,
        currency or "",
    )


def statement_rows(statement: Statement) -> list[tuple[Any, ...]]:
    """كشف واحد كصفوف: الرصيد الافتتاحي، الحركات، الرصيد الختامي.

    المدين والدائن عمودين منفصلين، وكل واحد موجب. الصف اللي ملهوش اتجاه
    مش هيتخمّن: `StatementLine.direction` جاي من القارئ، وأي قيمة تانية
    بتترفض بدل ما تتحول لمدين.
    """
    rows: list[tuple[Any, ...]] = []
    first_day = statement.lines[0].value_date if statement.lines else ""
    if statement.opening_balance is not None:
        rows.append(
            _row(
                day=first_day,
                reference=statement.reference,
                debit=None,
                credit=None,
                description=OPENING_DESCRIPTION,
                counterparty=None,
                balance=statement.opening_balance,
                currency=statement.currency,
            )
        )
    for line in statement.lines:
        if line.direction not in ("debit", "credit"):
            raise ValueError(
                f"a statement line has direction {line.direction!r}; "
                "a line is debit or credit, and it is not guessed"
            )
        debit = line.amount if line.direction == "debit" else None
        credit = line.amount if line.direction == "credit" else None
        rows.append(
            _row(
                day=line.value_date,
                reference=line.reference,
                debit=debit,
                credit=credit,
                description=line.description,
                counterparty=line.counterparty,
                balance=line.balance_after,
                currency=line.currency or statement.currency,
                value_date=line.value_date,
            )
        )
    last_day = statement.lines[-1].value_date if statement.lines else first_day
    if statement.closing_balance is not None:
        rows.append(
            _row(
                day=last_day,
                reference=statement.reference,
                debit=None,
                credit=None,
                description=CLOSING_DESCRIPTION,
                counterparty=None,
                balance=statement.closing_balance,
                currency=statement.currency,
            )
        )
    return rows


def read_statement_table(path: Path) -> tuple[str, list[tuple[Any, ...]]]:
    """الصيغة اللي اتقرا بيها الملف، وصفوفه."""
    statement = read_statement_file(path)
    return detect_statement_format(path) or statement.fmt, statement_rows(statement)
