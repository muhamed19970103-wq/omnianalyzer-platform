"""Signing a rule pack with a local key.

Signing here is a local HMAC-SHA256 over the pack's canonical JSON with a key
that never leaves this machine. It answers one question: are these bytes the
bytes that were reviewed? A changed rule, a changed source or a changed date
window all change the hash, so a tampered pack fails verification.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from omni.core.exceptions import OmniError
from omni.core.ids import canonical_json, sha256_hex
from omni.rules.models import RulePack

ALGORITHM = "hmac-sha256"
KEY_BYTES = 32


class SigningError(OmniError):
    """Raised when a pack cannot be signed or a signature cannot be read."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RULES-030", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a code from the rules range."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class Signature:
    """The detached signature of one pack."""

    algorithm: str
    key_id: str
    content_hash: str
    value: str
    signed_at: str

    def to_dict(self) -> dict[str, str]:
        """Serialise next to the pack file."""
        return {
            "algorithm": self.algorithm,
            "key_id": self.key_id,
            "content_hash": self.content_hash,
            "signature": self.value,
            "signed_at": self.signed_at,
        }


@dataclass(frozen=True, slots=True)
class Verification:
    """The outcome of verifying a signature."""

    ok: bool
    status: Literal[
        "verified", "hash_mismatch", "signature_mismatch", "unknown_algorithm", "key_mismatch"
    ]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {"ok": self.ok, "status": self.status, "reason": self.reason}


def generate_key(path: Path, *, key_id: str = "local-1") -> str:
    """Write a fresh random key to ``path`` and return the key id."""
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(KEY_BYTES)
    path.write_bytes(key)
    path.chmod(0o600)
    (path.with_suffix(path.suffix + ".id")).write_text(key_id, encoding="utf-8")
    return key_id


def load_key(path: Path) -> bytes:
    """Read a key file, refusing anything that is not the expected size."""
    if not path.exists():
        raise SigningError(
            "the signing key does not exist", code="OMNI-RULES-031", context={"path": str(path)}
        )
    key = path.read_bytes()
    if len(key) < KEY_BYTES:
        raise SigningError(
            "the signing key is shorter than the minimum",
            code="OMNI-RULES-032",
            context={"path": str(path), "bytes": len(key), "minimum": KEY_BYTES},
        )
    return key


def _mac(key: bytes, payload: bytes) -> str:
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def sign_pack(pack: RulePack, key: bytes, *, key_id: str = "local-1") -> Signature:
    """Sign a validated pack with a local key."""
    payload = canonical_json(pack.model_dump(mode="json"))
    return Signature(
        algorithm=ALGORITHM,
        key_id=key_id,
        content_hash=sha256_hex(payload),
        value=_mac(key, payload),
        signed_at=datetime.now(UTC).isoformat(),
    )


def verify_pack(pack: RulePack, signature: Signature, key: bytes) -> Verification:
    """Verify a signature against the pack as it is now."""
    if signature.algorithm != ALGORITHM:
        return Verification(
            ok=False,
            status="unknown_algorithm",
            reason=f"unsupported algorithm {signature.algorithm!r}",
        )
    payload = canonical_json(pack.model_dump(mode="json"))
    current_hash = sha256_hex(payload)
    if current_hash != signature.content_hash:
        return Verification(
            ok=False,
            status="hash_mismatch",
            reason="the pack content changed after it was signed",
        )
    expected = _mac(key, payload)
    if not hmac.compare_digest(expected, signature.value):
        return Verification(
            ok=False,
            status="signature_mismatch",
            reason="the signature does not match this key",
        )
    return Verification(ok=True, status="verified", reason="the pack is exactly what was signed")


def write_signature(signature: Signature, path: Path) -> Path:
    """Write a signature next to its pack as canonical JSON."""
    path.write_text(
        json.dumps(signature.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def read_signature(path: Path) -> Signature:
    """Read a detached signature file."""
    if not path.exists():
        raise SigningError(
            "the signature file does not exist", code="OMNI-RULES-033", context={"path": str(path)}
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        return Signature(
            algorithm=data["algorithm"],
            key_id=data["key_id"],
            content_hash=data["content_hash"],
            value=data["signature"],
            signed_at=data["signed_at"],
        )
    except KeyError as exc:
        raise SigningError(
            "the signature file is missing a field",
            code="OMNI-RULES-034",
            context={"path": str(path), "field": str(exc)},
        ) from exc
