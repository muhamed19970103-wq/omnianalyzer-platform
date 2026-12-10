"""Refusing a feature the licence does not grant, in the words the user reads.

The gate is a plain object over a check: ``allows`` answers, ``require`` raises
with the licence's own Arabic reason. Nothing here is wired into a layer that
already had a contract, so importing ``omni.licensing`` changes no existing
behaviour; the caller decides where a refusal belongs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from omni.core.exceptions import OmniError
from omni.licensing.keys import TrustedKeys
from omni.licensing.models import Feature, LicenceCheck, LicenceState
from omni.licensing.verify import Revoker, read_licence_file


class FeatureNotLicensedError(OmniError):
    """Raised when a licence does not grant the feature that was asked for."""

    def __init__(self, feature: Feature, check: LicenceCheck) -> None:
        """Carry the feature, the state and the licence's own reason."""
        super().__init__(
            f"«{feature.value}» مش متاح في ترخيصك: {check.message_ar}",
            code="OMNI-LICENCE-001",
            context={"feature": feature.value, "state": check.state.value},
        )
        self.feature = feature
        self.check = check


@dataclass(frozen=True)
class Enforcer:
    """The licence this run is working under."""

    check: LicenceCheck

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        trusted: TrustedKeys,
        *,
        now: date | None = None,
        revocation: Revoker | None = None,
    ) -> Enforcer:
        """Read and verify a licence file, then hold the answer."""
        return cls(read_licence_file(path, trusted, now=now, revocation=revocation))

    @classmethod
    def open_edition(cls) -> Enforcer:
        """An enforcer that grants nothing: the honest state when no file is given."""
        return cls(
            LicenceCheck(
                state=LicenceState.MISSING,
                message_ar="مفيش ترخيص متقرأ في التشغيل ده.",
            )
        )

    @property
    def valid(self) -> bool:
        """Whether the licence verified and is in date."""
        return self.check.usable

    def allows(self, feature: Feature) -> bool:
        """Whether this licence grants one feature."""
        return self.check.usable and feature in self.check.features

    def require(self, feature: Feature) -> None:
        """Raise :class:`FeatureNotLicensedError` unless the feature is granted."""
        if not self.allows(feature):
            raise FeatureNotLicensedError(feature, self.check)
