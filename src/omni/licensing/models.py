"""What a licence says, and what this installation is allowed to do.

A licence here is an offline file: a payload of claims and an Ed25519 signature
over the exact bytes of that payload. Verifying it needs only the public half of
the vendor's key, which is why the trusted keys ship with the product and the
private half never does. Nothing in this module reads a clock of its own; the
date is passed in, so a check is a pure function of the file and the day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any


class Edition(StrEnum):
    """The four editions a licence can name."""

    TRIAL = "trial"
    STANDARD = "standard"
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"


class Feature(StrEnum):
    """A capability that a licence either grants or does not.

    The names are the product's own surfaces, not internal modules, so a refusal
    can be written in the words the user saw in the interface.
    """

    PROFILE = "profile"
    CHART = "chart"
    REPORT = "report"
    NOTEBOOK = "notebook"
    BATCH = "batch"
    API = "api"
    SERVICE = "service"
    PLUGINS = "plugins"
    CONNECTORS = "connectors"
    OCR = "ocr"
    AUDIT_EXPORT = "audit_export"
    SCHEDULE = "schedule"


class LicenceState(StrEnum):
    """Where a licence file leaves this installation."""

    VALID = "valid"
    EXPIRED = "expired"
    NOT_YET_VALID = "not_yet_valid"
    UNTRUSTED_KEY = "untrusted_key"
    BAD_SIGNATURE = "bad_signature"
    MALFORMED = "malformed"
    MISSING = "missing"
    REVOKED = "revoked"


@dataclass(frozen=True)
class LicenceClaims:
    """The signed facts about one licence."""

    licence_id: str
    holder: str
    edition: Edition
    issued: date
    expires: date
    not_before: date | None = None
    extra_features: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """The claims as plain data, in the shape the signed payload uses."""
        return {
            "licence_id": self.licence_id,
            "holder": self.holder,
            "edition": self.edition.value,
            "issued": self.issued.isoformat(),
            "expires": self.expires.isoformat(),
            "not_before": self.not_before.isoformat() if self.not_before else None,
            "features": list(self.extra_features),
        }


@dataclass(frozen=True)
class LicenceCheck:
    """The answer to "may this installation do X", with the reason when not."""

    state: LicenceState
    message_ar: str
    claims: LicenceClaims | None = None
    key_id: str = ""
    features: frozenset[Feature] = frozenset()

    @property
    def usable(self) -> bool:
        """Whether the licence is valid today."""
        return self.state is LicenceState.VALID

    def to_dict(self) -> dict[str, Any]:
        """The check as plain data, for a command line or a log."""
        return {
            "state": self.state.value,
            "message_ar": self.message_ar,
            "key_id": self.key_id,
            "usable": self.usable,
            "features": sorted(feature.value for feature in self.features),
            "claims": self.claims.to_dict() if self.claims else None,
        }
