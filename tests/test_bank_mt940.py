"""MT940 statements, built from the SWIFT specification.

Written from the tag definitions (:20:, :25:, :60F:, :61:, :86:, :62F:), not
from a real bank statement; a real export is still needed per bank.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.bank import StatementError, read_statement

MT940 = """{1:F01NBEGEGCXAXXX0000000000}{2:I940NBEGEGCXAXXXN}{4:
:20:STMT-2026-12
:25:1234567890/EGP
:28C:14/1
:60F:C261201EGP5000,00
:61:2612021202D1250,75NTRF//INV-001
:86:ايجار المكتب لشهر ديسمبر
:61:2612051205C5000,00NTRF//INV-002
:86:دفعة عميل - تحويل
:62F:C261210EGP8749,25
-}"""

MT940_NO_CLOSE = """{4:
:20:STMT-2026-12
:25:1234567890/EGP
:28C:14/1
:60F:C261201EGP5000,00
:61:2612021202D1250,75NTRF//INV-001
-}"""

MT940_BAD_LINE = """{4:
:20:STMT-2026-12
:25:1234567890/EGP
:28C:14/1
:60F:C261201EGP5000,00
:61:this is not a statement line
:62F:C261210EGP5000,00
-}"""


def test_an_mt940_statement_reads_into_the_shared_shape() -> None:
    statement = read_statement(MT940)
    assert statement.source_format == "mt940"
    assert statement.account == "1234567890/EGP"
    assert statement.currency == "EGP"
    assert statement.opening_balance == Decimal("5000.00")
    assert statement.closing_balance == Decimal("8749.25")
    assert len(statement.transactions) == 2
    first, second = statement.transactions
    assert first.date == date(2026, 12, 2)
    assert first.debit == Decimal("1250.75")
    assert first.credit is None
    assert first.description == "ايجار المكتب لشهر ديسمبر"
    assert first.reference == "INV-001"
    assert first.source_format == "mt940"
    assert second.credit == Decimal("5000.00")
    assert second.description == "دفعة عميل - تحويل"


def test_an_mt940_statement_without_its_closing_balance_is_refused() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement(MT940_NO_CLOSE)
    assert caught.value.code == "OMNI-BNK-002"
    assert caught.value.context["reason"] == "truncated"


def test_an_mt940_line_that_is_not_a_statement_line_is_refused() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement(MT940_BAD_LINE)
    assert caught.value.code == "OMNI-BNK-002"
    assert "line" in caught.value.context
