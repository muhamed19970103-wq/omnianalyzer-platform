"""A way back in when the Windows account or the machine is gone.

`keyprotect` binds the project key to one Windows user on one machine. That is
the right protection and it has one consequence: if the account is deleted, the
profile is rebuilt, or the laptop is replaced, the wrapped key no longer opens
and nobody — not the user, not us — can recover the data.

This module is the second door. The same data key is wrapped a second time under
a recovery key the user writes down, printed once, and proven to have been
written down before the project is closed for the first time. The recovery key is
never stored: what is stored is the data key wrapped under it.

Nothing here touches the wrapping in `keyprotect`, and nothing here can recover a
key the user did not write down. A lost recovery key and a lost account means
lost data; that is the honest cost of not keeping a copy.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniError
from omni.storage.crypto import EncryptionKey, OmniCryptoError

__all__ = [
    "RECOVERY_FILE",
    "RECOVERY_SCHEME",
    "KeyRecoveryError",
    "RecoveryEntry",
    "challenge_groups",
    "check_confirmation",
    "key_from_text",
    "new_recovery_key",
    "open_entry",
    "require_confirmation",
    "seal_entry",
]

#: The file, next to the wrapped project key, that holds the second wrapping.
RECOVERY_FILE: Final[str] = "recovery.key"
RECOVERY_SCHEME: Final[str] = "recovery-v1"
RECOVERY_VERSION: Final[int] = 1
#: Bound into the ciphertext so a blob cannot be lifted into another purpose.
RECOVERY_AAD: Final[bytes] = b"omni.recovery.v1"
RECOVERY_BYTES: Final[int] = 32
GROUP: Final[int] = 4
GROUPS: Final[int] = 13
CHECK_CHARS: Final[int] = 4
#: Crockford base32: no I, L, O or U, so a written key cannot be misread.
ALPHABET: Final[str] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
#: How many groups a user has to retype to prove the key was written down.
PROOF_GROUPS: Final[int] = 3


class KeyRecoveryError(OmniError):
    """Raised when a recovery key is mistyped, missing, or cannot be used."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-110", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _encode(data: bytes, length: int) -> str:
    """Crockford base32 of ``data``, left-padded to exactly ``length`` characters."""
    bits = int.from_bytes(data, "big") << ((length * 5) - (len(data) * 8))
    return "".join(ALPHABET[(bits >> (5 * (length - 1 - index))) & 31] for index in range(length))


def _decode(text: str, byte_length: int) -> bytes:
    """Inverse of :func:`_encode` for a known byte length."""
    bits = 0
    for char in text:
        bits = (bits << 5) | ALPHABET.index(char)
    bits >>= (len(text) * 5) - (byte_length * 8)
    return bits.to_bytes(byte_length, "big")


def _checksum(raw: bytes) -> str:
    """Four characters that catch a single mistyped letter."""
    return _encode(hashlib.sha256(raw).digest()[:2], CHECK_CHARS)


def new_recovery_key() -> str:
    """A fresh recovery key, as the user writes it down: 13 groups and a check group."""
    raw = secrets.token_bytes(RECOVERY_BYTES)
    body = _encode(raw, GROUPS * GROUP)
    groups = [body[index : index + GROUP] for index in range(0, len(body), GROUP)]
    return "-".join([*groups, _checksum(raw)])


def key_from_text(text: str) -> bytes:
    """The raw key behind a written recovery key, refusing a mistyped one by name."""
    cleaned = "".join(char for char in text.upper() if char.isalnum())
    expected = (GROUPS * GROUP) + CHECK_CHARS
    if len(cleaned) != expected:
        raise KeyRecoveryError(
            f"a recovery key is {expected} characters, this one has {len(cleaned)}",
            code="OMNI-STORE-111",
        )
    unknown = sorted({char for char in cleaned if char not in ALPHABET})
    if unknown:
        raise KeyRecoveryError(
            f"a recovery key never contains {unknown}; I, L, O and U are not used",
            code="OMNI-STORE-112",
        )
    body, check = cleaned[:-CHECK_CHARS], cleaned[-CHECK_CHARS:]
    raw = _decode(body, RECOVERY_BYTES)
    if _checksum(raw) != check:
        raise KeyRecoveryError(
            "the recovery key does not check out: one of its characters is wrong",
            code="OMNI-STORE-113",
        )
    return raw


@dataclass(frozen=True, slots=True)
class RecoveryEntry:
    """The data key wrapped under the user's recovery key, as stored on disk."""

    key_id: str
    blob: str
    created_at: str = ""
    scheme: str = RECOVERY_SCHEME

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "version": RECOVERY_VERSION,
            "scheme": self.scheme,
            "key_id": self.key_id,
            "blob": self.blob,
            "created_at": self.created_at,
        }

    def save(self, path: Path) -> None:
        """Write the entry readable only by its owner, atomically."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> RecoveryEntry:
        """Read an entry written by :meth:`save`."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise KeyRecoveryError(
                f"no recovery entry at {path}: {exc}", code="OMNI-STORE-114"
            ) from exc
        if int(data.get("version", 0)) != RECOVERY_VERSION:
            raise KeyRecoveryError(
                "unsupported recovery entry version",
                code="OMNI-STORE-115",
                context={"version": data.get("version")},
            )
        return cls(
            key_id=str(data["key_id"]),
            blob=str(data["blob"]),
            created_at=str(data.get("created_at", "")),
            scheme=str(data.get("scheme", RECOVERY_SCHEME)),
        )


def seal_entry(data_key: EncryptionKey, path: Path) -> str:
    """Wrap ``data_key`` under a new recovery key, store the entry, return the key once.

    The recovery key itself is never written: what lands on disk is the data key
    wrapped under it, so a copy of the project is still useless without the paper.
    """
    text = new_recovery_key()
    wrapper = EncryptionKey.from_raw(key_from_text(text))
    entry = RecoveryEntry(
        key_id=data_key.key_id,
        blob=base64.b64encode(wrapper.encrypt(data_key.raw, aad=RECOVERY_AAD)).decode("ascii"),
        created_at=_now(),
    )
    entry.save(path)
    return text


def open_entry(entry: RecoveryEntry, text: str) -> EncryptionKey:
    """Recover the data key from an entry and the written key.

    Raises:
        KeyRecoveryError: the text is mistyped, or the entry does not unwrap with it.
    """
    wrapper = EncryptionKey.from_raw(key_from_text(text))
    try:
        raw = wrapper.decrypt(base64.b64decode(entry.blob), aad=RECOVERY_AAD)
    except (OmniCryptoError, ValueError) as exc:
        raise KeyRecoveryError(
            "this recovery key does not open this project: it belongs to another one, "
            "or one of its characters is wrong",
            code="OMNI-STORE-116",
        ) from exc
    data_key = EncryptionKey.from_raw(raw)
    if data_key.key_id != entry.key_id:
        raise KeyRecoveryError(
            "the recovery entry names a different key than the one it produced",
            code="OMNI-STORE-117",
        )
    return data_key


def challenge_groups(count: int = PROOF_GROUPS, *, seed: int | None = None) -> tuple[int, ...]:
    """Which groups to ask the user to retype, sorted so the question is stable."""
    if not 1 <= count <= GROUPS:
        raise KeyRecoveryError(
            f"a proof asks between 1 and {GROUPS} groups, not {count}", code="OMNI-STORE-118"
        )
    picked = secrets.SystemRandom().sample(range(GROUPS), count) if seed is None else None
    if picked is None:
        import random  # noqa: PLC0415 - only for a reproducible test seed

        picked = random.Random(seed).sample(range(GROUPS), count)  # noqa: S311 - a test seed
    return tuple(sorted(picked))


def _groups_of(text: str) -> list[str]:
    cleaned = "".join(char for char in text.upper() if char.isalnum())
    body = cleaned[: GROUPS * GROUP]
    return [body[index : index + GROUP] for index in range(0, len(body), GROUP)]


def check_confirmation(text: str, indices: Sequence[int], answers: Sequence[str]) -> bool:
    """Whether the retyped groups match the key: the proof it was written down."""
    if len(indices) != len(answers):
        raise KeyRecoveryError("one answer per group asked", code="OMNI-STORE-119")
    groups = _groups_of(text)
    return all(
        "".join(char for char in answer.upper() if char.isalnum()) == groups[index]
        for index, answer in zip(indices, answers, strict=True)
    )


def require_confirmation(
    text: str,
    ask: Callable[[int], str],
    *,
    indices: Sequence[int] | None = None,
) -> None:
    """Ask for a few groups and refuse to continue until they match.

    A button that says "I saved it" proves nothing. Retyping part of the key
    proves the paper exists, which is the only thing that makes the second door
    real. ``ask`` is the caller's prompt: it receives a group number and returns
    what the user typed.
    """
    asked = tuple(indices) if indices is not None else challenge_groups()
    answers = [ask(index) for index in asked]
    if not check_confirmation(text, asked, answers):
        raise KeyRecoveryError(
            "the groups typed back do not match the recovery key: write it down again "
            "before closing the project",
            code="OMNI-STORE-120",
        )
