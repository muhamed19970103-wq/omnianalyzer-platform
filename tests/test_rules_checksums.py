"""Tests for the checksum validators."""

from __future__ import annotations

import pytest

from omni.rules.checksums import (
    ean_check,
    egypt_trn_check,
    iban_check,
    luhn_check,
    mod97_10,
    saudi_vat_check,
    uae_trn_check,
    validate,
)


class TestIban:
    def test_a_valid_egyptian_iban(self) -> None:
        """A real-format Egyptian IBAN passes."""
        result = iban_check("EG380019000500000000263180002")
        assert result.ok
        assert result.reason == ""

    def test_spaces_and_case_are_tolerated(self) -> None:
        """Formatting is normalised before the check."""
        assert iban_check("eg38 0019 0005 0000 0000 2631 8000 2").ok

    def test_a_changed_digit_fails(self) -> None:
        """One wrong digit breaks the mod-97 checksum."""
        result = iban_check("EG380019000500000000263180003")
        assert not result.ok
        assert "mod-97" in result.reason

    def test_a_wrong_length_is_named(self) -> None:
        """The country length is checked before the checksum."""
        result = iban_check("EG38001900050000000026318000")
        assert not result.ok
        assert "29 characters" in result.reason

    def test_an_unknown_country_is_refused(self) -> None:
        """A country with no registered length is refused, not guessed."""
        result = iban_check("ZZ380019000500000000263180002")
        assert not result.ok
        assert "no length is registered" in result.reason

    def test_an_illegal_character_is_refused(self) -> None:
        """A character an IBAN cannot contain is refused."""
        assert not iban_check("EG38-0019-0005-0000-0000-2631-8000-@").ok


class TestOtherValidators:
    def test_mod97_matches_the_iban_definition(self) -> None:
        """The helper itself returns 1 for a valid IBAN."""
        assert mod97_10("0019000500000000263180002EG38") == 1

    def test_luhn(self) -> None:
        """Card numbers pass and fail Luhn as expected."""
        assert luhn_check("4111111111111111").ok
        assert not luhn_check("4111111111111112").ok

    def test_ean(self) -> None:
        """EAN-13 check digits are verified."""
        assert ean_check("4006381333931").ok
        assert not ean_check("4006381333932").ok
        assert not ean_check("123").ok

    def test_egyptian_trn_is_shape_only(self) -> None:
        """The Egyptian TRN has no check digit, and the validator says so."""
        result = egypt_trn_check("123456789")
        assert result.ok
        assert "shape only" in result.reason
        assert not egypt_trn_check("12345").ok

    def test_saudi_and_uae_shape_rules(self) -> None:
        """Saudi VAT numbers start and end with 3; UAE TRNs are 15 digits."""
        assert saudi_vat_check("300000000000003").ok
        assert not saudi_vat_check("400000000000003").ok
        assert uae_trn_check("100000000000003").ok
        assert not uae_trn_check("10000000000003").ok

    def test_unknown_validator(self) -> None:
        """A validator name that does not exist is refused."""
        result = validate("does-not-exist", "x")
        assert not result.ok
        assert "no validator named" in result.reason


@pytest.mark.parametrize(
    ("kind", "value", "expected"),
    [
        ("iban", "EG380019000500000000263180002", True),
        ("iban", "EG3800190005000000002631800021", False),
        ("luhn", "4111111111111111", True),
        ("ean", "4006381333931", True),
        ("eg-tr", "123456789", True),
        ("sa-vat", "300000000000003", True),
        ("ae-tr", "100000000000003", True),
    ],
)
def test_validate_dispatch(kind: str, value: str, expected: bool) -> None:
    """The dispatcher reaches the right validator."""
    assert validate(kind, value).ok is expected
