"""OFX statements, built from the specification (OFX 1.0.2 SGML and OFX 2 XML).

These samples are written from the published tags, not taken from a real bank
statement; a real export is still needed to confirm each bank's dialect.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.bank import StatementError, read_statement

OFX_V1 = """OFXHEADER:100
DATA:OFXSGML
VERSION:102

<OFX>
<BANKMSGSRSV1>
<STMTTRNRS>
<STMTRS>
<CURDEF>EGP
<BANKACCTFROM>
<ACCTID>1234567890
</BANKACCTFROM>
<BANKTRANLIST>
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261201120000
<TRNAMT>-1250.75
<FITID>TRN-001
<NAME>ايجار المكتب
</STMTTRN>
<STMTTRN>
<TRNTYPE>CREDIT
<DTPOSTED>20261205093000
<TRNAMT>5000.00
<FITID>TRN-002
<NAME>دفعة عميل
</STMTTRN>
</BANKTRANLIST>
<LEDGERBAL>
<BALAMT>3749.25
</LEDGERBAL>
</STMTRS>
</STMTTRNRS>
</BANKMSGSRSV1>
</OFX>
"""

OFX_V2 = """<?xml version="1.0" encoding="UTF-8"?>
<OFX>
  <BANKMSGSRSV1><STMTTRNRS><STMTRS>
    <CURDEF>EGP</CURDEF>
    <BANKACCTFROM><ACCTID>9876543210</ACCTID></BANKACCTFROM>
    <BANKTRANLIST>
      <STMTTRN>
        <TRNTYPE>DEBIT</TRNTYPE>
        <DTPOSTED>20261210</DTPOSTED>
        <TRNAMT>-300.00</TRNAMT>
        <FITID>TRN-900</FITID>
        <NAME>كهربا</NAME>
      </STMTTRN>
    </BANKTRANLIST>
    <LEDGERBAL><BALAMT>700.00</BALAMT></LEDGERBAL>
  </STMTRS></STMTTRNRS></BANKMSGSRSV1>
</OFX>
"""

OFX_BROKEN = """OFXHEADER:100
<OFX>
<BANKMSGSRSV1><STMTTRNRS><STMTRS>
<CURDEF>EGP
<BANKTRANLIST>
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261201
<FITID>TRN-404
<NAME>بدون مبلغ
</STMTTRN>
</BANKTRANLIST>
</STMTRS></STMTTRNRS></BANKMSGSRSV1>
</OFX>
"""


def test_an_ofx_v1_statement_reads_into_the_shared_shape() -> None:
    statement = read_statement(OFX_V1)
    assert statement.source_format == "ofx"
    assert statement.currency == "EGP"
    assert statement.account == "1234567890"
    assert statement.closing_balance == Decimal("3749.25")
    assert len(statement.transactions) == 2
    first, second = statement.transactions
    assert first.date == date(2026, 12, 1)
    assert first.debit == Decimal("1250.75")
    assert first.credit is None
    assert first.reference == "TRN-001"
    assert first.source_format == "ofx"
    assert first.description == "ايجار المكتب"
    assert second.credit == Decimal("5000.00")
    assert second.debit is None
    assert second.signed_amount == Decimal("5000.00")


def test_an_ofx_v2_statement_reads_too() -> None:
    statement = read_statement(OFX_V2)
    assert statement.source_format == "ofx"
    assert len(statement.transactions) == 1
    assert statement.transactions[0].debit == Decimal("300.00")
    assert statement.transactions[0].date == date(2026, 12, 10)


def test_an_ofx_transaction_without_an_amount_is_refused() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement(OFX_BROKEN)
    assert caught.value.code == "OMNI-BNK-003"
    assert caught.value.context["missing"] == "TRNAMT"


def test_a_truncated_ofx_statement_is_refused() -> None:
    truncated = OFX_V1.split("</OFX>", maxsplit=1)[0]
    with pytest.raises(StatementError) as caught:
        read_statement(truncated)
    assert caught.value.code == "OMNI-BNK-002"
    assert caught.value.context["reason"] == "truncated"
