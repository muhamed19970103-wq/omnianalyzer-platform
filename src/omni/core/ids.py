"""Deterministic identifiers and content addressing.

Every artefact in OmniAnalyzer (source file, dataset version, operation, value,
chart, report) is identified by a hash of its canonical content. Two runs that
produce the same content must produce the same identifier on any machine, so the
canonical form is defined here once and used everywhere.

Canonical JSON rules
--------------------
* Mapping keys are sorted by Unicode code point; keys must be ``str``.
* ``list``/``tuple`` keep order, ``set``/``frozenset`` are sorted after
  normalisation (their iteration order is not stable across processes).
* ``None``/``bool``/``int``/``str`` map to the obvious JSON values.
* ``Decimal`` becomes ``{"$decimal": "<str>"}`` so that ``Decimal("1.0")`` never
  collides with the string ``"1.0"``.
* ``float`` becomes ``{"$float": "<hex>"}`` using ``float.hex()``, which is
  exact and round-trips; ``nan``/``inf`` are encoded explicitly because JSON has
  no representation for them.
* ``datetime``/``date``/``time`` become tagged ISO-8601 strings; naive datetimes
  are rejected because a timestamp without a zone is not reproducible.
* ``UUID``, ``bytes`` and ``Enum`` members become tagged strings.
* Anything else raises :class:`CanonicalizationError`. Nothing is silently
  coerced, because a silent coercion is a silent hash change.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Final
from uuid import UUID

_CHUNK_SIZE: Final[int] = 1 << 20
_SHA256_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
_KIND_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


class CanonicalizationError(TypeError):
    """Raised when a value cannot be canonically serialised."""


@dataclass(frozen=True, slots=True)
class FileDigest:
    """SHA-256 of a file plus its byte size.

    ``size_bytes`` is stored so that a truncation that happens to preserve the
    prefix is still detectable, and so that immutability checks can report the
    real difference instead of only "hash mismatch".
    """

    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        """Reject a malformed digest or a negative size at construction time."""
        if not _SHA256_RE.match(self.sha256):
            raise CanonicalizationError(f"not a SHA-256 hex digest: {self.sha256!r}")
        if self.size_bytes < 0:
            raise CanonicalizationError("size_bytes must be >= 0")


def _normalize(value: Any) -> Any:  # noqa: PLR0911, PLR0912
    """Recursively convert ``value`` into canonical JSON-compatible data.

    The long branch chain is deliberate: it is a single dispatch table where the
    order of the checks *is* the contract (``bool`` before ``int``, ``datetime``
    before ``date``). Splitting it into helpers would hide that ordering.
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return {"$float": "nan"}
        if math.isinf(value):
            return {"$float": "inf" if value > 0 else "-inf"}
        return {"$float": value.hex()}
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise CanonicalizationError(f"non-finite Decimal cannot be hashed: {value!r}")
        return {"$decimal": str(value)}
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise CanonicalizationError(
                "naive datetime cannot be hashed; attach a timezone (tzinfo) first"
            )
        return {"$datetime": value.isoformat()}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, time):
        if value.tzinfo is None or value.utcoffset() is None:
            raise CanonicalizationError("naive time cannot be hashed; attach a tzinfo first")
        return {"$time": value.isoformat()}
    if isinstance(value, UUID):
        return {"$uuid": str(value)}
    if isinstance(value, bytes):
        return {"$bytes": base64.b64encode(value).decode("ascii")}
    if isinstance(value, Enum):
        return _normalize(value.value)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError(
                    f"mapping keys must be str, got {type(key).__name__}: {key!r}"
                )
            out[key] = _normalize(item)
        return out
    if isinstance(value, Set):
        return [_normalize(item) for item in sorted(value, key=repr)]
    if isinstance(value, Sequence):
        return [_normalize(item) for item in value]
    raise CanonicalizationError(
        f"cannot canonically serialise {type(value).__name__}; "
        "convert it to a supported primitive or implement __canonical__"
    )


def canonical_json(value: Any) -> bytes:
    """Return the canonical UTF-8 JSON encoding of ``value``.

    The output is byte-identical for equal logical content regardless of
    dictionary insertion order, set iteration order or platform.
    """
    normalized = _normalize(value)
    text = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """Return the lowercase hex SHA-256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Return the lowercase hex SHA-256 of ``text`` encoded as UTF-8."""
    return sha256_hex(text.encode("utf-8"))


def sha256_file(path: str | Path, *, chunk_size: int = _CHUNK_SIZE) -> FileDigest:
    """Stream a file through SHA-256 and return its digest and size.

    Streaming keeps memory bounded for multi-gigabyte sources, which is the
    normal case for the files this platform ingests.
    """
    if chunk_size < 1:
        raise CanonicalizationError("chunk_size must be >= 1")
    hasher = hashlib.sha256()
    size = 0
    file_path = Path(path)
    with file_path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            size += len(block)
            hasher.update(block)
    return FileDigest(sha256=hasher.hexdigest(), size_bytes=size)


def stable_id(kind: str, payload: Any) -> str:
    """Return a deterministic identifier ``<kind>_<32 hex chars>``.

    ``payload`` is canonically serialised, so the identifier depends on content
    only - never on time, process id or insertion order.
    """
    if not _KIND_RE.match(kind):
        raise CanonicalizationError(
            f"invalid id kind {kind!r}; expected lower_snake_case, max 32 chars"
        )
    digest = sha256_hex(canonical_json(payload))
    return f"{kind}_{digest[:32]}"


def is_sha256_hex(value: str) -> bool:
    """Return True when ``value`` is a lowercase 64-character SHA-256 digest."""
    return bool(_SHA256_RE.match(value))
