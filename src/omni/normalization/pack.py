"""The normalization catalogue as a signed, versioned pack.

The catalogue lives in Python today, so its integrity is the integrity of the
repository. A pack is the same catalogue as data - every rule with its id, its
Arabic sentence, its source and the date that source was read - hashed and signed
with a local key, so a reviewer can answer one question with evidence: are these
the rules that were reviewed?

The signature reuses the mechanism and the file format of
``omni.rules.signing`` (HMAC-SHA256 over canonical JSON, a detached ``.sig`` file
next to the pack). It does not reuse that module's private MAC helper, because a
normalization pack is not a ``RulePack``: it has no jurisdiction window and no
expressions, and forcing it into that model would invent fields it does not have.

A pack also knows which catalogue it claims to describe. :meth:`coverage_gap`
compares the pack's rule ids with the rules this build ships, so a signed pack
from an older build cannot be read as if it covered the current one.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from omni.core.ids import canonical_json, sha256_hex
from omni.normalization.rules import RETRIEVED_ON, NormalizationRule, all_rules
from omni.rules.signing import (
    Signature,
    SigningError,
    generate_key,
    load_key,
    read_signature,
    write_signature,
)

#: What a pack file says it is, so a reader never guesses the shape.
SCHEMA: Final[str] = "omni.normalization.pack/1"

#: The version this build ships. A rule change is a version change.
PACK_VERSION: Final[str] = "1.0.0"

#: The suffix of the detached signature next to a pack.
SIGNATURE_SUFFIX: Final[str] = ".sig"


class PackError(ValueError):
    """Raised when a pack cannot be written, read, or trusted."""


@dataclass(frozen=True, slots=True)
class NormalizationPack:
    """A versioned bundle of normalization rules, as data."""

    version: str
    rules: tuple[NormalizationRule, ...]
    created_at: str
    retrieved_on: str = RETRIEVED_ON
    schema: str = SCHEMA

    @property
    def rule_ids(self) -> tuple[str, ...]:
        """The ids in the pack, in the order they are written."""
        return tuple(rule.id for rule in self.rules)

    @property
    def sources(self) -> tuple[str, ...]:
        """The distinct sources the pack rests on, sorted."""
        return tuple(sorted({rule.source for rule in self.rules}))

    def payload(self) -> dict[str, Any]:
        """The pack as plain data, in a stable order.

        Rules are sorted by id so that a catalogue reordered in Python produces
        the same bytes, and a signature that survives an edit that changes
        nothing.
        """
        return {
            "schema": self.schema,
            "version": self.version,
            "created_at": self.created_at,
            "retrieved_on": self.retrieved_on,
            "sources": list(self.sources),
            "rules": [rule.to_dict() for rule in sorted(self.rules, key=lambda item: item.id)],
        }

    def content_hash(self) -> str:
        """SHA-256 of the canonical payload: the identity of this pack."""
        return sha256_hex(canonical_json(self.payload()))

    def to_json(self) -> str:
        """The pack file, canonical and readable."""
        return json.dumps(self.payload(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    def coverage_gap(self, rules: tuple[NormalizationRule, ...] | None = None) -> tuple[str, ...]:
        """Rule ids this build ships that the pack does not cover."""
        shipped = {rule.id for rule in (all_rules() if rules is None else rules)}
        return tuple(sorted(shipped - set(self.rule_ids)))

    def unknown_rules(self, rules: tuple[NormalizationRule, ...] | None = None) -> tuple[str, ...]:
        """Rule ids the pack carries that this build does not know."""
        shipped = {rule.id for rule in (all_rules() if rules is None else rules)}
        return tuple(sorted(set(self.rule_ids) - shipped))


def build_pack(
    *,
    version: str = PACK_VERSION,
    rules: tuple[NormalizationRule, ...] | None = None,
    created_at: str | None = None,
) -> NormalizationPack:
    """Build a pack from the catalogue, or from a candidate catalogue."""
    chosen = all_rules() if rules is None else rules
    return NormalizationPack(
        version=version,
        rules=tuple(sorted(chosen, key=lambda item: item.id)),
        created_at=created_at or datetime.now(UTC).isoformat(),
    )


def _mac(key: bytes, payload: bytes) -> str:
    """The MAC over a pack's canonical bytes, the same shape rules signing uses."""
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def sign(pack: NormalizationPack, key: bytes, *, key_id: str = "local-1") -> Signature:
    """Sign a pack with a local key."""
    payload = canonical_json(pack.payload())
    return Signature(
        algorithm="hmac-sha256",
        key_id=key_id,
        content_hash=sha256_hex(payload),
        value=_mac(key, payload),
        signed_at=datetime.now(UTC).isoformat(),
    )


def verify(pack: NormalizationPack, signature: Signature, key: bytes) -> tuple[bool, str]:
    """Verify a signature against the pack as it is now."""
    if signature.algorithm != "hmac-sha256":
        return False, f"unsupported algorithm {signature.algorithm!r}"
    payload = canonical_json(pack.payload())
    if sha256_hex(payload) != signature.content_hash:
        return False, "the pack content changed after it was signed"
    if not hmac.compare_digest(_mac(key, payload), signature.value):
        return False, "the signature does not match this key"
    return True, "the pack is exactly what was signed"


def export_pack(
    path: Path | str,
    *,
    key: bytes,
    version: str = PACK_VERSION,
    key_id: str = "local-1",
    rules: tuple[NormalizationRule, ...] | None = None,
    created_at: str | None = None,
) -> tuple[Path, Path]:
    """Write the pack and its detached signature, and return both paths."""
    target = Path(path)
    pack = build_pack(version=version, rules=rules, created_at=created_at)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(pack.to_json(), encoding="utf-8")
    signature_path = write_signature(
        sign(pack, key, key_id=key_id), target.with_suffix(target.suffix + SIGNATURE_SUFFIX)
    )
    return target, signature_path


def read_pack(path: Path | str) -> NormalizationPack:
    """Read a pack file into the model, without trusting it yet."""
    target = Path(path)
    if not target.exists():
        raise PackError(f"the pack does not exist: {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise PackError(f"the pack schema is {data.get('schema')!r}, not {SCHEMA!r}")
    known = {field.name for field in fields(NormalizationRule)}
    try:
        # A written pack carries the read date of each rule's source; the model
        # holds that date once, for the whole catalogue, so it is dropped here.
        rules = tuple(
            NormalizationRule(**{key: value for key, value in rule.items() if key in known})
            for rule in data["rules"]
        )
    except (KeyError, TypeError) as error:
        raise PackError(f"a rule in the pack cannot be read: {error}") from error
    return NormalizationPack(
        version=str(data.get("version", "")),
        rules=rules,
        created_at=str(data.get("created_at", "")),
        retrieved_on=str(data.get("retrieved_on", "")),
    )


def load_verified_pack(path: Path | str, *, key: bytes) -> NormalizationPack:
    """Read a pack, verify its signature, and refuse anything that does not match.

    A pack that does not verify is not a pack: it is bytes. It is raised, never
    returned with a warning, so a caller cannot use it by accident.
    """
    target = Path(path)
    pack = read_pack(target)
    signature = read_signature(target.with_suffix(target.suffix + SIGNATURE_SUFFIX))
    ok, reason = verify(pack, signature, key)
    if not ok:
        raise PackError(f"the pack did not verify: {reason}")
    return pack


def verify_pack_file(path: Path | str, *, key: bytes) -> tuple[bool, str]:
    """Verify a pack on disk without raising, for a screen that shows the answer."""
    try:
        load_verified_pack(path, key=key)
    except (PackError, SigningError, OSError, json.JSONDecodeError) as error:
        return False, str(error)
    return True, "the pack is exactly what was signed"


__all__ = [
    "PACK_VERSION",
    "SCHEMA",
    "SIGNATURE_SUFFIX",
    "NormalizationPack",
    "PackError",
    "build_pack",
    "export_pack",
    "generate_key",
    "load_key",
    "load_verified_pack",
    "read_pack",
    "sign",
    "verify",
    "verify_pack_file",
]
