"""Offline licence verification and the edition/feature flags it drives.

A licence is a JSON document holding claims and an Ed25519 signature over the
exact bytes of those claims. Verification needs only a public key, so it works
with no network and no server, and a tampered file is refused by the signature
rather than by a policy. The package answers two questions and nothing else:
"is this file trusted and in date" (:func:`read_licence_file`) and "may this
installation use this feature" (:class:`Enforcer`). See docs/licensing-model.md.
"""

from omni.licensing.editions import (
    EDITION_FEATURES,
    allows,
    features_for,
    unknown_extras,
)
from omni.licensing.gate import Enforcer, FeatureNotLicensedError
from omni.licensing.keys import TrustedKeys, read_public_key
from omni.licensing.mint import generate_keypair, mint, write_licence
from omni.licensing.models import (
    Edition,
    Feature,
    LicenceCheck,
    LicenceClaims,
    LicenceState,
)
from omni.licensing.revocation import (
    REVOCATION_FORMAT,
    REVOCATION_VERSION,
    RevocationCheck,
    RevocationList,
    RevocationState,
    mint_revocation,
    read_revocation_file,
    verify_revocation,
)
from omni.licensing.verify import (
    FORMAT,
    FORMAT_VERSION,
    canonical,
    read_licence_file,
    verify_document,
)

__all__ = [
    "EDITION_FEATURES",
    "FORMAT",
    "FORMAT_VERSION",
    "REVOCATION_FORMAT",
    "REVOCATION_VERSION",
    "Edition",
    "Enforcer",
    "Feature",
    "FeatureNotLicensedError",
    "LicenceCheck",
    "LicenceClaims",
    "LicenceState",
    "RevocationCheck",
    "RevocationList",
    "RevocationState",
    "TrustedKeys",
    "allows",
    "canonical",
    "features_for",
    "generate_keypair",
    "mint",
    "mint_revocation",
    "read_licence_file",
    "read_public_key",
    "read_revocation_file",
    "unknown_extras",
    "verify_document",
    "verify_revocation",
    "write_licence",
]
