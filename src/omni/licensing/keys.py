"""The public keys this installation trusts, and nothing else.

A trusted key is named by an id that the licence file also names, so a file
signed by the wrong key is refused by name instead of being reported as a
corrupt signature. Keys are read from a folder of ``*.pub`` files whose name is
the key id; a key may be PEM (``BEGIN PUBLIC KEY``) or the raw 32 bytes in
base64. No private key is ever read here.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

#: An Ed25519 public key is 32 raw bytes.
KEY_BYTES = 32


def read_public_key(text: str) -> bytes:
    """Read a public key from PEM or from base64 of the raw 32 bytes."""
    stripped = text.strip()
    if "BEGIN PUBLIC KEY" in stripped:
        loaded = serialization.load_pem_public_key(stripped.encode("utf-8"))
        if not isinstance(loaded, Ed25519PublicKey):
            raise ValueError("المفتاح مش Ed25519")
        return loaded.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    try:
        raw = base64.b64decode(stripped, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError(f"المفتاح مش PEM ولا base64 صالح: {error}") from error
    if len(raw) != KEY_BYTES:
        raise ValueError(f"طول المفتاح {len(raw)} بايت، والمتوقع {KEY_BYTES}")
    return raw


@dataclass(frozen=True)
class TrustedKeys:
    """A set of public keys, each named by the id a licence refers to."""

    keys: Mapping[str, bytes] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> TrustedKeys:
        """A set with no keys: every licence is then untrusted by definition."""
        return cls()

    @classmethod
    def of(cls, keys: Mapping[str, bytes]) -> TrustedKeys:
        """Build a set from raw keys, refusing anything that is not 32 bytes."""
        for key_id, raw in keys.items():
            if len(raw) != KEY_BYTES:
                raise ValueError(f"المفتاح {key_id} طوله {len(raw)} بايت، والمتوقع {KEY_BYTES}")
        return cls(dict(keys))

    @classmethod
    def from_directory(cls, folder: str | Path) -> TrustedKeys:
        """Read every ``*.pub`` file in a folder, the file name being the key id."""
        root = Path(folder)
        if not root.is_dir():
            raise ValueError(f"مجلد المفاتيح مش موجود: {root}")
        found: dict[str, bytes] = {}
        for path in sorted(root.glob("*.pub")):
            try:
                found[path.stem] = read_public_key(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ValueError(f"{path.name}: {error}") from error
        return cls(found)

    def key(self, key_id: str) -> bytes | None:
        """The raw public key for an id, or ``None`` when it is not trusted."""
        return self.keys.get(key_id)

    def key_ids(self) -> tuple[str, ...]:
        """The ids this installation trusts, in order."""
        return tuple(sorted(self.keys))
