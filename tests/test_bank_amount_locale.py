"""الرقم في كشف البنك بيتقري بمعيار الصيغة، أو بيترفض — مش بيتخمّن.

`camt.053` معيار ISO 20022 والفاصلة العشرية فيه نقطة، و`MT940` من SWIFT
فاصلته العشرية فاصلة، ومفيش في التلاتة فاصل آلاف. الكود القديم كان بيمسح
الفاصلة على إنها آلاف، فملف camt مكتوب بـ`1500,00` كان بيرجع `150000`:
مية ضعف، من غير رسالة، وفحص الرصيد بيأكّده لأن كل سطر اتضرب في نفس الرقم.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_bank import CAMT, MT940, OFX_SGML
from omni.bank.model import StatementError
from omni.bank.ofx import read_ofx as read_ofx_strict
from omni.readers.bank import ReaderError, read_camt, read_mt940, read_ofx


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _replace_amount(text: str, old: str, new: str) -> str:
    """بدّل مبلغ واحد في المستند، وتأكد إن البدل حصل فعلًا."""
    assert old in text, old
    return text.replace(old, new, 1)


# ------------------------------------------------------------------ camt.053


@pytest.mark.parametrize(
    "written",
    ["1500,00", "1.500,00", "1,500.00"],
    ids=["comma-decimal", "european", "thousands"],
)
def test_a_camt_amount_that_breaks_iso_20022_is_refused(tmp_path: Path, written: str) -> None:
    """أي فاصلة عشرية غير النقطة في camt = ملف مخالف للمعيار، مش رقم يتخمّن."""
    text = _replace_amount(CAMT, ">1500.00<", f">{written}<")
    path = _write(tmp_path, "statement.xml", text)
    with pytest.raises(ReaderError) as caught:
        read_camt(path)
    assert caught.value.code == "OMNI-RDR-074", caught.value


def test_the_balance_check_can_no_longer_confirm_a_scaled_statement(tmp_path: Path) -> None:
    """الملف اللي كان بيرجع 150000 ورصيد «مطابق» بقى يترفض قبل ما يوصل للرصيد."""
    text = CAMT
    for old, new in (
        (">1500.00<", ">1500,00<"),
        (">2500.00<", ">2500,00<"),
        (">5000.00<", ">5000,00<"),
        (">6000.00<", ">6000,00<"),
    ):
        text = _replace_amount(text, old, new)
    path = _write(tmp_path, "comma.xml", text)
    with pytest.raises(ReaderError) as caught:
        read_camt(path)
    assert caught.value.code == "OMNI-RDR-074"


def test_a_camt_amount_that_follows_the_standard_still_reads(tmp_path: Path) -> None:
    """الملف الصح زي ما هو: نفس الأرقام اللي في المستند."""
    statement = read_camt(_write(tmp_path, "ok.xml", CAMT))
    assert str(statement.opening_balance) == "5000.00"
    assert [str(line.amount) for line in statement.lines] == ["1500.00", "2500.00"]
    assert statement.balance_matches() is True


# --------------------------------------------------------------------- MT940


def test_an_mt940_amount_written_with_a_dot_is_refused(tmp_path: Path) -> None:
    """MT940 فاصلته العشرية فاصلة؛ `5000.00` كانت بتتقري `500000`."""
    text = MT940.replace("5000,00", "5000.00").replace("6000,00", "6000.00")
    path = _write(tmp_path, "statement.mt940", text)
    with pytest.raises(ReaderError) as caught:
        read_mt940(path)
    assert caught.value.code == "OMNI-RDR-074"


def test_an_mt940_amount_that_follows_the_standard_still_reads(tmp_path: Path) -> None:
    """الملف الصح زي ما هو."""
    statement = read_mt940(_write(tmp_path, "ok.mt940", MT940))
    assert [str(line.amount) for line in statement.lines] == ["1500.00", "2500.00"]


# ----------------------------------------------------------------------- OFX


def test_an_ofx_amount_with_a_decimal_comma_is_refused(tmp_path: Path) -> None:
    """القارئ التاني لـOFX (`omni.bank.ofx`) كان بيمسح الفاصلة برضه."""
    text = _replace_amount(OFX_SGML, "<TRNAMT>-1500.00</TRNAMT>", "<TRNAMT>-1500,00</TRNAMT>")
    path = _write(tmp_path, "statement.ofx", text)
    with pytest.raises(StatementError) as caught:
        read_ofx_strict(path.read_text(encoding="utf-8"))
    assert caught.value.code == "OMNI-BNK-005"


def test_the_readers_bank_ofx_refuses_it_too(tmp_path: Path) -> None:
    """نفس الملف على القارئ التاني: رفض، مش `150000`."""
    text = _replace_amount(OFX_SGML, "<TRNAMT>-1500.00</TRNAMT>", "<TRNAMT>-1500,00</TRNAMT>")
    path = _write(tmp_path, "statement2.ofx", text)
    with pytest.raises(ReaderError) as caught:
        read_ofx(path)
    assert caught.value.code == "OMNI-RDR-074"


def test_an_ofx_amount_that_follows_the_standard_still_reads(tmp_path: Path) -> None:
    """OFX بالنقطة زي ما هو."""
    path = _write(tmp_path, "ok.ofx", OFX_SGML)
    assert [str(line.amount) for line in read_ofx(path).lines] == ["1500.00", "2500.00"]
    strict = read_ofx_strict(path.read_text(encoding="utf-8"))
    assert [str(item.debit or item.credit) for item in strict.transactions] == [
        "1500.00",
        "2500.00",
    ]
