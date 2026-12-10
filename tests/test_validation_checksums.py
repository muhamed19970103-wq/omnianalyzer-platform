"""Checksums as findings: wrong, unverifiable, and shape-only are three answers."""

from __future__ import annotations

from omni.validation.checksums import arabic_reason, validate_column, validate_identifier

#: The example IBAN the rules-engine tests use: a real Egyptian IBAN shape.
GOOD_IBAN = "EG380019000500000000263180002"
BAD_IBAN = "EG380019000500000000263180003"


class TestIban:
    """A valid IBAN passes; a wrong check digit fails and both reasons are carried."""

    def test_a_valid_iban_passes_silently(self) -> None:
        """A correct identifier is not a finding."""
        result = validate_identifier("iban", GOOD_IBAN)
        assert result.ok
        assert result.findings == ()

    def test_spaces_and_case_are_tolerated(self) -> None:
        """A number copied from a PDF carries spaces and lower case."""
        assert validate_identifier("iban", "eg38 0019 0005 0000 0000 2631 8000 2").ok

    def test_a_changed_digit_fails_with_an_arabic_reason(self) -> None:
        """The finding is an error, and the sentence is Arabic."""
        result = validate_identifier("iban", BAD_IBAN)
        assert not result.ok
        assert result.findings[0].code == "OMNI-VAL-040"
        assert "mod-97" in result.findings[0].message_ar

    def test_the_english_reason_is_kept_as_evidence(self) -> None:
        """A developer can still see which test failed, in the validator's words."""
        result = validate_identifier("iban", BAD_IBAN)
        assert "checksum" in result.findings[0].evidence["detail_en"]


class TestUnknownIsNotWrong:
    """An identifier of a kind we cannot verify is unverifiable, not wrong."""

    def test_a_country_without_a_registered_length_cannot_be_verified(self) -> None:
        """An unregistered country is a gap in the table, not a forged number."""
        result = validate_identifier("iban", "ZZ5900500000000000000000000")
        assert result.findings[0].code == "OMNI-VAL-041"
        assert result.ok  # a warning, so the row is not thrown out on a gap in our table

    def test_an_unknown_validator_is_reported(self) -> None:
        """A check that does not exist must not look like a check that passed."""
        result = validate_identifier("no_such_kind", "123")
        assert result.findings[0].code == "OMNI-VAL-042"


class TestShapeOnly:
    """A length-and-shape check says it checked the shape only."""

    def test_a_tax_id_with_no_check_digit_says_so(self) -> None:
        """Nine digits prove the shape and nothing else, and the finding says so."""
        result = validate_identifier("eg-tr", "123456789")
        assert result.findings[0].code == "OMNI-VAL-043"
        assert result.ok

    def test_the_wrong_number_of_digits_is_an_error(self) -> None:
        """A seven-digit Egyptian TRN is wrong, not unverifiable."""
        result = validate_identifier("eg-tr", "1234567")
        assert result.findings[0].code == "OMNI-VAL-040"


class TestOtherKinds:
    """Tax ids and the other identifier kinds go through the same registry."""

    def test_a_luhn_number(self) -> None:
        """A card number that fails Luhn is reported, not stored."""
        assert validate_identifier("luhn", "4111111111111111").ok
        assert not validate_identifier("luhn", "4111111111111112").ok

    def test_an_ean(self) -> None:
        """A barcode check digit is arithmetic, and it is checked."""
        assert validate_identifier("ean", "4006381333931").ok
        assert not validate_identifier("ean", "4006381333932").ok


class TestAColumn:
    """A whole column is checked and every row keeps its own label."""

    def test_the_failing_row_is_named(self) -> None:
        """A column check points at the row, not at the table."""
        rows = [{"iban": GOOD_IBAN}, {"iban": BAD_IBAN}]
        result = validate_column(rows, "iban", "iban", subject="vendors")
        assert len(result.findings) == 1
        assert result.findings[0].subject == "vendors[1].iban"

    def test_empty_cells_are_skipped(self) -> None:
        """A missing identifier is a required-field problem, not a checksum one."""
        assert validate_column([{"iban": ""}], "iban", "iban").findings == ()


class TestTheTranslation:
    """The Arabic reason for each checksum outcome."""

    def test_a_known_reason_becomes_arabic(self) -> None:
        """The Arabic sentence replaces the validator's English one."""
        assert arabic_reason("the mod-97 checksum does not match") == "بصمة mod-97 لا تطابق"

    def test_an_unknown_reason_is_quoted_not_dropped(self) -> None:
        """A new validator reason reaches the report instead of an empty sentence."""
        assert arabic_reason("something new") == "something new"
