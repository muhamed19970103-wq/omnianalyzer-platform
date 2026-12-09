"""Duplicate vendors and related-party indicators.

Two vendor records for one supplier split the spend, hide a volume discount and
make a duplicate payment easy. The tests here name the evidence that joined two
records: a similar name, a shared bank account, a shared address or a shared
phone. A shared bank account between a vendor and an employee is a related-party
indicator, not a conclusion, and it is reported as an indicator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from omni.analysis.dedup import similarity
from omni.rules.normalize import fold

#: Names at or above this similarity are treated as the same supplier.
DEFAULT_NAME_THRESHOLD = 0.92


@dataclass(frozen=True, slots=True)
class Vendor:
    """A vendor record with the fields that can join it to another record."""

    vendor_id: str
    name: str
    address: str = ""
    iban: str = ""
    phone: str = ""
    contact: str = ""


@dataclass(frozen=True, slots=True)
class VendorMatch:
    """Two records that look like one supplier, with the evidence."""

    left: str
    right: str
    score: float
    evidence: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "left": self.left,
            "right": self.right,
            "score": round(self.score, 6),
            "evidence": list(self.evidence),
        }


def _fold(value: str) -> str:
    return fold(value).strip().lower()


def _compact(value: str) -> str:
    return "".join(_fold(value).split())


def duplicate_vendors(
    vendors: list[Vendor], *, name_threshold: float = DEFAULT_NAME_THRESHOLD
) -> list[VendorMatch]:
    """Pairs of vendor records that are probably one supplier."""
    out: list[VendorMatch] = []
    for index, left in enumerate(vendors):
        for right in vendors[index + 1 :]:
            evidence: list[str] = []
            score = similarity(_fold(left.name), _fold(right.name))
            if score >= name_threshold:
                evidence.append(f"name similarity {score:.4f}")
            if left.iban and _compact(left.iban) == _compact(right.iban):
                evidence.append("same bank account")
            if left.address and _compact(left.address) == _compact(right.address):
                evidence.append("same address")
            if left.phone and _compact(left.phone) == _compact(right.phone):
                evidence.append("same phone")
            if evidence:
                out.append(VendorMatch(left.vendor_id, right.vendor_id, score, tuple(evidence)))
    return out


@dataclass(frozen=True, slots=True)
class RelatedPartyIndicator:
    """A vendor and a person sharing an identifier, reported as an indicator."""

    vendor_id: str
    person_id: str
    field_name: str

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view."""
        return {
            "vendor_id": self.vendor_id,
            "person_id": self.person_id,
            "field": self.field_name,
        }


def related_party_indicators(
    vendors: list[Vendor], people: list[Vendor]
) -> list[RelatedPartyIndicator]:
    """Vendors sharing a bank account, phone or address with an employee record.

    The person records use the same shape as a vendor record: an id, a name and the
    identifiers. The match is on the identifiers only; a similar name is not enough
    to call a relationship.
    """
    out: list[RelatedPartyIndicator] = []
    for vendor in vendors:
        for person in people:
            for name, left, right in (
                ("iban", vendor.iban, person.iban),
                ("phone", vendor.phone, person.phone),
                ("address", vendor.address, person.address),
            ):
                if left and right and _compact(left) == _compact(right):
                    out.append(RelatedPartyIndicator(vendor.vendor_id, person.vendor_id, name))
    return out
