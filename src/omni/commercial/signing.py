"""Signing an update manifest, and checking that signature before anything else.

The licence module already carries an Ed25519 scheme over canonical JSON bytes,
so an update manifest uses exactly the same primitives: the vendor signs the
payload with the private key that never leaves their machine, and the installed
product verifies with the public key it ships. What the signature buys is the one
thing an update channel must have - a file that says "version 0.2.0 comes from
us" cannot be turned into a file that says something else by anyone who can
write to the download folder or the network in between.

Nothing here downloads, installs or decides anything; it signs bytes and it
answers yes or no about bytes.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping
from typing import Any, Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from omni.core.exceptions import OmniError
from omni.licensing.verify import canonical

__all__ = [
    "ALGORITHM",
    "SigningError",
    "load_private_key",
    "sign_payload",
    "signature_matches",
]

#: The only signature scheme an update manifest may name.
ALGORITHM: Final = "ed25519"


class SigningError(OmniError):
    """Raised when a key cannot be read or a signature cannot be produced."""

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        """Carry the reason under the update-signing code."""
        super().__init__(message, code="OMNI-UPD-002", context=context)


def load_private_key(private_pem: bytes | str) -> Ed25519PrivateKey:
    """Read the vendor's Ed25519 private key, or say why it cannot be used."""
    raw = private_pem.encode("utf-8") if isinstance(private_pem, str) else private_pem
    try:
        loaded = serialization.load_pem_private_key(raw, password=None)
    except (ValueError, TypeError) as error:
        raise SigningError(f"المفتاح الخاص مش مقروء: {error}") from error
    if not isinstance(loaded, Ed25519PrivateKey):
        raise SigningError("المفتاح الخاص مش Ed25519؛ التحديثات بتتوقّع Ed25519")
    return loaded


def sign_payload(payload: Mapping[str, Any], private_pem: bytes | str) -> str:
    """Sign a manifest payload and return the signature as base64 text.

    The bytes that are signed are the canonical ones - sorted keys, no spaces,
    UTF-8 - so the same payload signs identically on any machine, and the
    verifier never has to guess at formatting.
    """
    key = load_private_key(private_pem)
    return base64.b64encode(key.sign(canonical(payload))).decode("ascii")


def signature_matches(payload: Mapping[str, Any], signature: str, public_key: bytes) -> bool:
    """Whether ``signature`` is this payload's signature by ``public_key``.

    A malformed signature is a mismatch, not an exception: the caller's question
    is whether the file can be trusted, and an unreadable signature answers it.
    """
    try:
        raw = base64.b64decode(signature, validate=True)
    except (binascii.Error, ValueError):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(raw, canonical(payload))
    except InvalidSignature:
        return False
    return True
