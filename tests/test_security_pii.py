"""Personal data is found by pattern plus a real check, masked, and recorded.

Every positive case here carries a value that passes its own check (Luhn, a real
birth date, mod-97), and every negative case is a number that looks right and
fails the check. That is the difference between a masker people trust and one
they switch off.
"""

from __future__ import annotations

import hashlib

import polars as pl
import pytest

from omni.security import PiiKind, detect, luhn_ok, mask, mask_frame


def _valid_iban(bban: str = "3800190012345678901234567") -> str:
    """Build an Egyptian-shaped IBAN whose check digits actually pass mod-97."""
    digits = "".join(str(int(character, 36)) for character in bban + "EG00")
    check = 98 - (int(digits) % 97)
    return f"EG{check:02d}{bban}"


def test_a_phone_is_masked_and_keeps_its_last_four() -> None:
    """Both the local and the international form are found."""
    result = mask("اتصل على 01012345678 أو +201012345678 بكرة")
    assert [item.kind for item in result.findings] == [PiiKind.EG_PHONE, PiiKind.EG_PHONE]
    assert "01012345678" not in result.masked
    assert result.masked.count("5678") == 2
    assert result.record.counts == (("eg_phone", 2),)


def test_an_email_keeps_its_domain_and_hides_the_local_part() -> None:
    """Support can still see which provider it was, not who it was."""
    result = mask("راسل ahmed.ali@example.com")
    assert result.masked == "راسل a***@example.com"
    assert result.findings[0].kind is PiiKind.EMAIL


def test_a_card_is_found_only_when_it_passes_luhn() -> None:
    """A number that looks like a card and fails the check is left alone."""
    good = mask("بطاقة 4111 1111 1111 1111")
    assert good.findings[0].kind is PiiKind.CARD
    assert "4111 1111 1111 1111" not in good.masked
    assert good.masked.endswith("1111")
    bad = mask("رقم 4111 1111 1111 1112")
    assert bad.findings == ()
    assert bad.masked == "رقم 4111 1111 1111 1112"
    assert luhn_ok("4111111111111111")
    assert not luhn_ok("4111111111111112")


def test_a_national_id_must_encode_a_possible_birth_date() -> None:
    """14 digits starting with 2 or 3, but month 13 is not a person."""
    real = mask("الرقم القومي 30101011234567")
    assert real.findings[0].kind is PiiKind.EG_NATIONAL_ID
    assert "30101011234567" not in real.masked
    impossible = mask("الرقم القومي 30113011234567")
    assert impossible.findings == ()


def test_an_iban_must_pass_mod_97() -> None:
    """The check digits are what make it an account number and not a long string."""
    iban = _valid_iban()
    found = mask(f"الحساب {iban}")
    assert found.findings[0].kind is PiiKind.EG_IBAN
    assert iban not in found.masked
    wrong = iban[:-1] + ("0" if iban[-1] != "0" else "1")
    assert mask(f"الحساب {wrong}").findings == ()


def test_the_record_proves_the_run_without_keeping_the_data() -> None:
    """Hashes in, hashes out, counts per kind, and no raw value anywhere."""
    text = "هاتف 01012345678 وبريد a@b.co"
    result = mask(text)
    assert result.record.input_sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert result.record.output_sha256 == hashlib.sha256(result.masked.encode("utf-8")).hexdigest()
    serialised = str(result.record.to_dict())
    assert "01012345678" not in serialised
    assert "a@b.co" not in serialised
    assert result.record.to_dict()["counts"] == {"eg_phone": 1, "email": 1}


def test_findings_never_carry_the_whole_value() -> None:
    """A finding is a position and a preview, and the preview is already masked."""
    for finding in detect("01012345678 ahmed@example.com 4111111111111111"):
        assert "*" in finding.preview
        assert finding.end > finding.start


def test_masking_is_deterministic_and_keeps_everything_else() -> None:
    """Same input, same output, and the words around the data are untouched."""
    text = "محمد دفع 150 جنيه ورقمه 01098765432"
    first = mask(text)
    second = mask(text)
    assert first.masked == second.masked
    assert first.record == second.record
    assert "محمد دفع 150 جنيه ورقمه" in first.masked


def test_keep_last_controls_how_much_stays_readable() -> None:
    """Zero keeps nothing; a negative count is a caller's mistake."""
    assert mask("01012345678", keep_last=0).masked == "*" * 11
    assert mask("01012345678", keep_last=2).masked.endswith("78")
    with pytest.raises(ValueError, match="سالب"):
        mask("01012345678", keep_last=-1)


def test_a_frame_is_masked_column_by_column_with_a_record_each() -> None:
    """Only the named columns change, nulls stay null, and each column has its record."""
    frame = pl.DataFrame(
        {
            "name": ["منى", "أحمد"],
            "phone": ["01012345678", None],
            "amount": [10, 20],
        }
    )
    masked, records = mask_frame(frame, ["phone"])
    assert masked["name"].to_list() == ["منى", "أحمد"]
    assert masked["amount"].to_list() == [10, 20]
    assert masked["phone"].to_list()[0].endswith("5678")
    assert masked["phone"].to_list()[1] is None
    assert len(records) == 1
    assert records[0].counts == (("eg_phone", 1),)
    with pytest.raises(ValueError, match="أعمدة مش موجودة"):
        mask_frame(frame, ["email"])
