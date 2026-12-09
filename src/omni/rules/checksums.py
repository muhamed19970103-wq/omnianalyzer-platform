"""Checksum validators.

Each validator returns a :class:`Check` with the verdict and the reason, so a
report can say why an identifier was refused. A validator never repairs an
identifier and never pads it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Check:
    """The verdict of one checksum validation."""

    ok: bool
    kind: str
    value: str
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {"ok": self.ok, "kind": self.kind, "value": self.value, "reason": self.reason}


#: IBAN length per country, from the ISO 13616 registry.
IBAN_LENGTHS: dict[str, int] = {
    "AE": 23,
    "BH": 22,
    "DE": 22,
    "EG": 29,
    "ES": 24,
    "FR": 27,
    "GB": 22,
    "JO": 30,
    "KW": 30,
    "LB": 28,
    "MA": 28,
    "NL": 18,
    "OM": 23,
    "PS": 29,
    "QA": 29,
    "SA": 24,
    "SD": 18,
    "TN": 24,
    "TR": 26,
    "YE": 30,
}


def _letters_to_digits(text: str) -> str:
    return "".join(str(int(char, 36)) if char.isalpha() else char for char in text)


def mod97_10(text: str) -> int:
    """Return the ISO 7064 mod 97-10 remainder of an alphanumeric string."""
    digits = _letters_to_digits(text)
    remainder = 0
    for index in range(0, len(digits), 8):
        chunk = digits[index : index + 8]
        remainder = int(f"{remainder}{chunk}") % 97
    return remainder


def iban_check(value: str) -> Check:
    """Validate an IBAN: country, length, characters, then the mod-97 checksum."""
    compact = re.sub(r"[\s-]", "", value).upper()
    if len(compact) < 5:
        return Check(False, "iban", value, "shorter than any IBAN")
    country = compact[:2]
    if not country.isalpha():
        return Check(False, "iban", value, "the first two characters are not a country code")
    expected = IBAN_LENGTHS.get(country)
    if expected is None:
        return Check(False, "iban", value, f"no length is registered for country {country}")
    if len(compact) != expected:
        return Check(
            False,
            "iban",
            value,
            f"{country} IBANs are {expected} characters, this one is {len(compact)}",
        )
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", compact):
        return Check(False, "iban", value, "the body has a character an IBAN cannot contain")
    rearranged = compact[4:] + compact[:4]
    if mod97_10(rearranged) != 1:
        return Check(False, "iban", value, "the mod-97 checksum does not match")
    return Check(True, "iban", value, "")


def luhn_check(value: str) -> Check:
    """Validate a Luhn (mod 10) number, used by payment cards."""
    digits = re.sub(r"\D", "", value)
    if len(digits) < 8:
        return Check(False, "luhn", value, "fewer than eight digits")
    total = 0
    for position, char in enumerate(reversed(digits)):
        digit = int(char)
        if position % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    if total % 10 != 0:
        return Check(False, "luhn", value, "the Luhn checksum does not match")
    return Check(True, "luhn", value, "")


def ean_check(value: str) -> Check:
    """Validate an EAN-8 or EAN-13 barcode."""
    digits = re.sub(r"\D", "", value)
    if len(digits) not in {8, 13}:
        return Check(False, "ean", value, "an EAN has 8 or 13 digits")
    body, check_digit = digits[:-1], int(digits[-1])
    total = 0
    for position, char in enumerate(reversed(body)):
        weight = 3 if position % 2 == 0 else 1
        total += int(char) * weight
    expected = (10 - total % 10) % 10
    if expected != check_digit:
        return Check(False, "ean", value, f"the check digit should be {expected}")
    return Check(True, "ean", value, "")


def egypt_trn_check(value: str) -> Check:
    """Validate the shape of an Egyptian tax registration number.

    The Egyptian TRN is nine digits with no check digit, so this validator can
    only prove the shape. A wrong-but-well-shaped number is not detectable here,
    and the result says so in ``reason`` rather than implying more.
    """
    digits = re.sub(r"\D", "", value)
    if len(digits) != 9:
        return Check(False, "eg-tr", value, "an Egyptian TRN is nine digits")
    return Check(True, "eg-tr", value, "shape only: the TRN carries no check digit")


def saudi_vat_check(value: str) -> Check:
    """Validate a Saudi VAT registration number (15 digits, 3…3)."""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 15:
        return Check(False, "sa-vat", value, "a Saudi VAT number is 15 digits")
    if not digits.startswith("3") or not digits.endswith("3"):
        return Check(False, "sa-vat", value, "a Saudi VAT number starts and ends with 3")
    return Check(True, "sa-vat", value, "shape only: the number carries no check digit")


def uae_trn_check(value: str) -> Check:
    """Validate the shape of a UAE tax registration number (15 digits)."""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 15:
        return Check(False, "ae-tr", value, "a UAE TRN is 15 digits")
    return Check(True, "ae-tr", value, "shape only: the TRN carries no check digit")


VALIDATORS = {
    "iban": iban_check,
    "luhn": luhn_check,
    "ean": ean_check,
    "eg-tr": egypt_trn_check,
    "sa-vat": saudi_vat_check,
    "ae-tr": uae_trn_check,
}


def validate(kind: str, value: str) -> Check:
    """Run a validator by name."""
    validator = VALIDATORS.get(kind)
    if validator is None:
        return Check(False, kind, value, f"no validator named {kind!r}")
    return validator(value)
