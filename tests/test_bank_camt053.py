"""CAMT.053 statements, built from the ISO 20022 specification.

Written from the published message structure (Document > BkToCstmrStmt > Stmt >
Ntry / Bal), not from a real bank statement.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.bank import StatementError, read_statement

CAMT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
  <BkToCstmrStmt>
    <Stmt>
      <Id>STMT-2026-12</Id>
      <Acct><Id><IBAN>EG380019000500000000263180002</IBAN></Id><Ccy>EGP</Ccy></Acct>
      <Bal>
        <Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp>
        <Amt Ccy="EGP">5000.00</Amt>
        <CdtDbtInd>CRDT</CdtDbtInd>
      </Bal>
      <Bal>
        <Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp>
        <Amt Ccy="EGP">8749.25</Amt>
        <CdtDbtInd>CRDT</CdtDbtInd>
      </Bal>
      <Ntry>
        <Amt Ccy="EGP">1250.75</Amt>
        <CdtDbtInd>DBIT</CdtDbtInd>
        <BookgDt><Dt>2026-12-02</Dt></BookgDt>
        <AcctSvcrRef>REF-001</AcctSvcrRef>
        <NtryDtls><TxDtls>
          <RmtInf><Ustrd>ايجار المكتب لشهر ديسمبر</Ustrd></RmtInf>
        </TxDtls></NtryDtls>
      </Ntry>
      <Ntry>
        <Amt Ccy="EGP">5000.00</Amt>
        <CdtDbtInd>CRDT</CdtDbtInd>
        <BookgDt><Dt>2026-12-05</Dt></BookgDt>
        <AcctSvcrRef>REF-002</AcctSvcrRef>
        <NtryDtls><TxDtls><RmtInf><Ustrd>دفعة عميل</Ustrd></RmtInf></TxDtls></NtryDtls>
      </Ntry>
    </Stmt>
  </BkToCstmrStmt>
</Document>
"""

CAMT_NO_INDICATOR = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
  <BkToCstmrStmt><Stmt>
    <Id>STMT-BROKEN</Id>
    <Ntry>
      <Amt Ccy="EGP">1250.75</Amt>
      <BookgDt><Dt>2026-12-02</Dt></BookgDt>
    </Ntry>
  </Stmt></BkToCstmrStmt>
</Document>
"""

CAMT_NOT_XML = "<Document><BkToCstmrStmt><Stmt><Ntry>"


def test_a_camt053_statement_reads_into_the_shared_shape() -> None:
    statement = read_statement(CAMT)
    assert statement.source_format == "camt053"
    assert statement.currency == "EGP"
    assert statement.account == "EG380019000500000000263180002"
    assert statement.opening_balance == Decimal("5000.00")
    assert statement.closing_balance == Decimal("8749.25")
    assert len(statement.transactions) == 2
    first, second = statement.transactions
    assert first.date == date(2026, 12, 2)
    assert first.debit == Decimal("1250.75")
    assert first.credit is None
    assert first.reference == "REF-001"
    assert first.description == "ايجار المكتب لشهر ديسمبر"
    assert first.source_format == "camt053"
    assert second.credit == Decimal("5000.00")
    assert second.signed_amount == Decimal("5000.00")


def test_a_camt053_entry_without_a_credit_debit_indicator_is_refused() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement(CAMT_NO_INDICATOR)
    assert caught.value.code == "OMNI-BNK-003"
    assert caught.value.context["missing"] == "CdtDbtInd"


def test_a_camt053_file_that_is_not_well_formed_is_refused() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement(CAMT_NOT_XML)
    assert caught.value.code == "OMNI-BNK-002"


def test_an_unknown_format_is_refused_by_name() -> None:
    with pytest.raises(StatementError) as caught:
        read_statement("date,description,amount\n2026-12-01,coffee,-30\n")
    assert caught.value.code == "OMNI-BNK-001"
