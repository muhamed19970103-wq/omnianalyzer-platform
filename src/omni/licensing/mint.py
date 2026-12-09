"""Making a licence: a keypair, and a signed document.

This lives in the package because the tests mint their own licences with their
own throwaway keys, and because the operator tool has to do the same thing. It is
not a hole in the scheme: minting needs the private key, and the private key is
never in this repository, never in the build and never read by anything that runs
on a customer's machine. What ships is the public half, which can only verify.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from omni.licensing.models import LicenceClaims
from omni.licensing.verify import FORMAT, FORMAT_VERSION, canonical


def generate_keypair() -> tuple[bytes, bytes]:
    """A fresh Ed25519 keypair as ``(private PEM, public PEM)``."""
    private = Ed25519PrivateKey.generate()
    private_pem = private.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def mint(claims: LicenceClaims, private_pem: bytes, *, key_id: str) -> bytes:
    """Sign the claims and return the licence document a customer receives."""
    if not key_id.strip():
        raise ValueError("الترخيص لازم يحدد رقم المفتاح اللي وقّعه")
    private = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise TypeError("المفتاح الخاص مش Ed25519")
    payload = claims.to_dict()
    signature = private.sign(canonical(payload))
    document = {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "key_id": key_id,
        "algorithm": "ed25519",
        "payload": payload,
        "signature": base64.b64encode(signature).decode("ascii"),
    }
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )


def write_licence(
    path: str | Path, claims: LicenceClaims, private_pem: bytes, *, key_id: str
) -> Path:
    """Mint a licence and write it where the customer will read it."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(mint(claims, private_pem, key_id=key_id))
    return target
