"""One entity, one record, whatever source it came from.

The record keeps the source text exactly as the source had it (``name``,
``address``, ``raw``) and derives comparison keys on demand, so a decision can
always be read back against the characters that produced it. Nothing here
normalises the stored value: the log quotes the original, and the key travels
beside it.

``HARD_IDENTIFIER_KINDS`` is the load-bearing distinction of the module. A tax
number, a national id, a commercial registration and an IBAN are issued once per
legal entity, so two records that disagree on one of them are two entities no
matter how alike their names look. A customer number and a ledger account number
are minted by the system that printed them, so they corroborate a match but never
prove one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Final

from omni.analysis.cross_source.keys import (
    address_tokens,
    identifier_key,
)
from omni.analysis.cross_source.keys import (
    email_key as _email_key,
)
from omni.analysis.cross_source.keys import (
    name_key as _name_key,
)
from omni.analysis.cross_source.keys import (
    phone_key as _phone_key,
)
from omni.core.exceptions import OmniValueError


class SourceKind(StrEnum):
    """Where a sighting of the entity came from."""

    EXCEL = "excel"
    PDF = "pdf"
    DATABASE = "database"
    CSV = "csv"
    MANUAL = "manual"


#: The word the interface shows for each source, in the product's language.
SOURCE_LABELS_AR: Final[dict[SourceKind, str]] = {
    SourceKind.EXCEL: "إكسل",
    SourceKind.PDF: "PDF",
    SourceKind.DATABASE: "قاعدة بيانات",
    SourceKind.CSV: "CSV",
    SourceKind.MANUAL: "إدخال يدوي",
}


class IdentifierKind(StrEnum):
    """A number that may name the same entity in two sources."""

    TAX_ID = "tax_id"
    NATIONAL_ID = "national_id"
    COMMERCIAL_REGISTRY = "commercial_registry"
    IBAN = "iban"
    ACCOUNT_NO = "account_no"
    CUSTOMER_NO = "customer_no"


#: Issued once per legal entity: a disagreement proves two entities, an agreement
#: proves one. Everything outside this set only corroborates.
HARD_IDENTIFIER_KINDS: Final[frozenset[IdentifierKind]] = frozenset(
    {
        IdentifierKind.TAX_ID,
        IdentifierKind.NATIONAL_ID,
        IdentifierKind.COMMERCIAL_REGISTRY,
        IdentifierKind.IBAN,
    }
)

#: The word the interface shows for each identifier, in the product's language.
IDENTIFIER_LABELS_AR: Final[dict[IdentifierKind, str]] = {
    IdentifierKind.TAX_ID: "الرقم الضريبي",
    IdentifierKind.NATIONAL_ID: "الرقم القومي",
    IdentifierKind.COMMERCIAL_REGISTRY: "السجل التجاري",
    IdentifierKind.IBAN: "رقم الآيبان",
    IdentifierKind.ACCOUNT_NO: "رقم الحساب",
    IdentifierKind.CUSTOMER_NO: "كود العميل",
}


#: A SHA-256 digest is this many hex characters.
_SHA256_HEX_LEN: Final[int] = 64
#: An ISO-4217 code is this many letters.
_ISO_CURRENCY_LEN: Final[int] = 3


def is_hard(kind: IdentifierKind) -> bool:
    """Whether a disagreement on ``kind`` separates two entities."""
    return kind in HARD_IDENTIFIER_KINDS


@dataclass(frozen=True, slots=True)
class SourceStamp:
    """Where one record was read from, precisely enough to re-open it.

    ``uri`` names the file or the database, ``location`` names the place inside
    it ("العملاء!row 14", "page 3", "customers[88]"), and ``sha256`` is the digest
    of the bytes when the reader had them. A record without a digest still
    reconciles; it just cannot be turned into a provenance record until the
    importer supplies one.
    """

    kind: SourceKind
    uri: str
    location: str = ""
    sha256: str = ""

    def __post_init__(self) -> None:
        """Refuse a stamp that cannot be traced back to anything."""
        if not self.uri.strip():
            raise OmniValueError(
                "a source stamp needs the file or database it came from",
                code="OMNI-XSRC-003",
                context={"kind": self.kind.value},
            )
        digest = self.sha256.strip().lower()
        if digest and (
            len(digest) != _SHA256_HEX_LEN
            or not all(c in "0123456789abcdef" for c in digest)
        ):
            raise OmniValueError(
                "sha256 must be 64 lowercase hex characters",
                code="OMNI-XSRC-004",
                context={"sha256": self.sha256},
            )

    @property
    def label(self) -> str:
        """A short human label: source kind, uri and location."""
        where = f"{self.uri} {self.location}".strip()
        return f"{self.kind.value} {where}"

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view."""
        return {
            "kind": self.kind.value,
            "uri": self.uri,
            "location": self.location,
            "sha256": self.sha256,
        }


@dataclass(frozen=True, slots=True)
class Identifier:
    """One identifier as written, with the key it compares on."""

    kind: IdentifierKind
    raw: str
    key: str = ""

    def __post_init__(self) -> None:
        """Derive the comparison key, and refuse a value that has none."""
        computed = identifier_key(self.kind, self.raw)
        if not computed:
            raise OmniValueError(
                f"{self.kind.value} {self.raw!r} has no digits or characters to compare",
                code="OMNI-XSRC-001",
                context={"kind": self.kind.value, "raw": self.raw},
            )
        object.__setattr__(self, "key", self.key or computed)

    @property
    def hard(self) -> bool:
        """Whether this identifier decides identity on its own."""
        return is_hard(self.kind)

    @property
    def label_ar(self) -> str:
        """The identifier's name in the product's language."""
        return IDENTIFIER_LABELS_AR[self.kind]

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view that keeps the value the source printed."""
        return {"kind": self.kind.value, "raw": self.raw, "key": self.key}


@dataclass(frozen=True, slots=True)
class EntityRecord:
    """One sighting of an entity, typed and traceable.

    ``raw`` holds the source values exactly as they were read, as ordered pairs
    so the record stays hashable and its order stays the order of the source. The
    adapters fill it; the decision log quotes it.
    """

    record_id: str
    source: SourceStamp
    name: str = ""
    aliases: tuple[str, ...] = ()
    identifiers: tuple[Identifier, ...] = ()
    address: str = ""
    phone: str = ""
    email: str = ""
    amount: Decimal | None = None
    currency: str = ""
    raw: tuple[tuple[str, str], ...] = field(default=(), compare=False, hash=False)

    def __post_init__(self) -> None:
        """Reject the two mistakes that would silently corrupt a match."""
        if not self.record_id.strip():
            raise OmniValueError(
                "a record needs an id so the decision log can name it",
                code="OMNI-XSRC-005",
                context={"source": self.source.label},
            )
        if isinstance(self.amount, float):
            raise OmniValueError(
                "amount must be a Decimal; a float amount is a silent rounding bug",
                code="OMNI-XSRC-002",
                context={"record_id": self.record_id, "amount": repr(self.amount)},
            )
        if self.amount is not None and not isinstance(self.amount, Decimal):
            raise OmniValueError(
                "amount must be a Decimal",
                code="OMNI-XSRC-002",
                context={"record_id": self.record_id, "type": type(self.amount).__name__},
            )
        code = self.currency.strip().upper()
        if code and (len(code) != _ISO_CURRENCY_LEN or not code.isalpha()):
            raise OmniValueError(
                "currency must be a three-letter ISO code",
                code="OMNI-XSRC-006",
                context={"record_id": self.record_id, "currency": self.currency},
            )
        object.__setattr__(self, "currency", code)

    @property
    def names(self) -> tuple[str, ...]:
        """Every spelling of the name this sighting offers, primary one first."""
        return tuple(n for n in (self.name, *self.aliases) if n.strip())

    @property
    def display(self) -> str:
        """A name to show a person when the record has no name field."""
        if self.name.strip():
            return self.name
        if self.identifiers:
            return f"{self.identifiers[0].label_ar} {self.identifiers[0].raw}"
        return self.record_id

    @property
    def name_key(self) -> str:
        """The name folded to the tokens that identify this business."""
        return _name_key(self.name)

    @property
    def address_key(self) -> tuple[str, ...]:
        """The address's identity tokens."""
        return address_tokens(self.address)

    @property
    def phone_key(self) -> str:
        """The subscriber digits of the phone number, so a country code is ignored."""
        return _phone_key(self.phone)

    @property
    def email_key(self) -> str:
        """The email address folded for comparison."""
        return _email_key(self.email)

    def identifier(self, kind: IdentifierKind) -> Identifier | None:
        """The first identifier of ``kind``, or ``None``."""
        for item in self.identifiers:
            if item.kind is kind:
                return item
        return None

    @property
    def raw_dict(self) -> dict[str, str]:
        """The source values as a plain mapping, for a report or a screen."""
        return dict(self.raw)

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view; the amount stays a string, never a float."""
        return {
            "record_id": self.record_id,
            "source": self.source.to_dict(),
            "name": self.name,
            "aliases": list(self.aliases),
            "identifiers": [item.to_dict() for item in self.identifiers],
            "address": self.address,
            "phone": self.phone,
            "email": self.email,
            "amount": None if self.amount is None else format(self.amount, "f"),
            "currency": self.currency,
            "raw": [[key, value] for key, value in self.raw],
        }
