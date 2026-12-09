"""The password lives in one encrypted file, and every other file holds a reference.

A database password cannot go into a project file, a log line or a report, and it
cannot be kept in memory between runs either, or the user retypes it every time.
So it goes into a small encrypted store: AES-256-GCM from
:mod:`omni.storage.crypto`, one ciphertext per reference, the reference bound in as
additional authenticated data so an entry cannot be moved to another slot, and a
key file the owner alone can read.

Nothing here returns the secret to a caller that asked for a listing: ``refs()``
gives the slots, never the values, and the object's ``repr`` shows the path and the
number of entries.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from omni.connectors.base import ConnectorError
from omni.storage.crypto import EncryptionKey, OmniCryptoError

STORE_VERSION: Final[int] = 1
STORE_PERMISSIONS: Final[int] = 0o600
MAX_SECRET_LENGTH: Final[int] = 4096
MAX_REF_LENGTH: Final[int] = 256


class SecretStoreError(ConnectorError):
    """Raised when the secret store cannot be read, written or unlocked."""

    def __init__(
        self, message: str, *, code: str = "OMNI-CON-050", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(slots=True)
class SecretStore:
    """One encrypted file of named secrets, unlocked by one key file."""

    path: Path
    key: EncryptionKey

    def __post_init__(self) -> None:
        """Normalise the path; the file itself is created on first write."""
        self.path = Path(self.path)

    @classmethod
    def open(cls, path: str | Path, keyfile: str | Path) -> SecretStore:
        """Open the store, creating the key file the first time it is used."""
        key_path = Path(keyfile)
        if key_path.exists():
            try:
                key = EncryptionKey.load(key_path)
            except OmniCryptoError as exc:
                raise SecretStoreError(
                    "the secret store key file could not be read",
                    code="OMNI-CON-051",
                    context={"keyfile": str(key_path), "reason": str(exc)},
                ) from exc
        else:
            key = EncryptionKey.generate()
            key.save(key_path)
        return cls(path=Path(path), key=key)

    def __contains__(self, ref: object) -> bool:
        """Whether a reference has a stored secret."""
        return isinstance(ref, str) and ref in self._read()

    def __repr__(self) -> str:
        """Describe the store without naming a single secret."""
        return f"SecretStore(path={str(self.path)!r}, entries={len(self._read())})"

    def refs(self) -> tuple[str, ...]:
        """Every reference the store holds, sorted. The values are not returned."""
        return tuple(sorted(self._read()))

    def put(self, ref: str, secret: str) -> None:
        """Store (or replace) the secret for one reference."""
        slot = self._check_ref(ref)
        if not secret:
            raise SecretStoreError(
                "the secret is empty",
                code="OMNI-CON-052",
                context={"ref": slot},
            )
        if len(secret) > MAX_SECRET_LENGTH:
            raise SecretStoreError(
                "the secret is longer than this store accepts",
                code="OMNI-CON-052",
                context={"ref": slot, "length": len(secret), "max": MAX_SECRET_LENGTH},
            )
        entries = self._read()
        sealed = self.key.encrypt(secret.encode("utf-8"), aad=slot.encode("utf-8"))
        entries[slot] = base64.b64encode(sealed).decode("ascii")
        self._write(entries)

    def get(self, ref: str) -> str:
        """Return the secret for one reference, or raise."""
        slot = self._check_ref(ref)
        entries = self._read()
        blob = entries.get(slot)
        if blob is None:
            raise SecretStoreError(
                "there is no stored secret under this reference",
                code="OMNI-CON-053",
                context={"ref": slot, "known": sorted(entries)},
            )
        try:
            plain = self.key.decrypt(base64.b64decode(blob), aad=slot.encode("utf-8"))
        except (OmniCryptoError, ValueError) as exc:
            raise SecretStoreError(
                "the stored secret could not be decrypted with this key",
                code="OMNI-CON-054",
                context={"ref": slot, "reason": str(exc)},
            ) from exc
        return plain.decode("utf-8")

    def discard(self, ref: str) -> bool:
        """Forget one reference; returns whether it was there."""
        slot = self._check_ref(ref)
        entries = self._read()
        if slot not in entries:
            return False
        del entries[slot]
        self._write(entries)
        return True

    def _check_ref(self, ref: str) -> str:
        """Refuse an empty or oversized reference before it reaches the file."""
        slot = str(ref).strip()
        if not slot:
            raise SecretStoreError(
                "a secret needs a reference; an empty one would overwrite another secret",
                code="OMNI-CON-055",
            )
        if len(slot) > MAX_REF_LENGTH:
            raise SecretStoreError(
                "the reference is longer than this store accepts",
                code="OMNI-CON-055",
                context={"length": len(slot), "max": MAX_REF_LENGTH},
            )
        return slot

    def _read(self) -> dict[str, str]:
        """Read the file; a missing file is an empty store, not an error."""
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SecretStoreError(
                "the secret store file is not readable",
                code="OMNI-CON-056",
                context={"path": str(self.path), "reason": str(exc)},
            ) from exc
        if not isinstance(data, dict) or data.get("version") != STORE_VERSION:
            raise SecretStoreError(
                "the secret store file has an unsupported format",
                code="OMNI-CON-057",
                context={"path": str(self.path), "version": data.get("version")},
            )
        entries = data.get("entries") or {}
        if not isinstance(entries, dict):
            raise SecretStoreError(
                "the secret store file is corrupted: entries is not a mapping",
                code="OMNI-CON-057",
                context={"path": str(self.path)},
            )
        return {str(key): str(value) for key, value in entries.items()}

    def _write(self, entries: dict[str, str]) -> None:
        """Write the store atomically, readable only by its owner."""
        payload = {"version": STORE_VERSION, "key_id": self.key.key_id, "entries": entries}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
            tmp.chmod(STORE_PERMISSIONS)
            tmp.replace(self.path)
        except OSError as exc:
            raise SecretStoreError(
                "the secret store could not be written",
                code="OMNI-CON-058",
                context={"path": str(self.path), "reason": str(exc)},
            ) from exc


def resolve_secret(store: SecretStore | None, ref: str) -> str:
    """Return the secret a profile points at, or explain which piece is missing."""
    if not ref:
        raise SecretStoreError(
            "the connection profile has no stored password reference",
            code="OMNI-CON-059",
        )
    if store is None:
        raise SecretStoreError(
            "the connection needs a password but no secret store was opened",
            code="OMNI-CON-059",
            context={"ref": ref},
        )
    return store.get(ref)
