"""Content-addressed object store.

Every object is named by the SHA-256 of its plaintext, so identical content is
stored once and any byte change produces a different key. Objects are written
atomically (temp file, ``fsync``, ``os.replace``, directory ``fsync``), so a
crash leaves either the old state or the new one, never a half-written object.

The object file carries its own small header::

    b"OMNIOBJ1" | flags(1) | header_len(4, big endian) | header(JSON) | payload

``flags`` bit 0 means zstd-compressed, bit 1 means AES-GCM-encrypted. The header
records the plaintext size, media type and (when encrypted) the key id, which is
what makes a store self-describing: :meth:`ContentAddressedStore.get_bytes`
verifies the plaintext hash before returning anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import zstandard

from omni.core.exceptions import OmniError
from omni.storage.crypto import EncryptionKey

MAGIC: Final[bytes] = b"OMNIOBJ1"
FORMAT_VERSION: Final[int] = 1
FLAG_ZSTD: Final[int] = 1
FLAG_ENCRYPTED: Final[int] = 2
HASH_BYTES: Final[int] = 32
CHUNK: Final[int] = 1 << 20
COMPRESS_MIN_BYTES: Final[int] = 256
HEADER_LEN_BYTES: Final[int] = 4


class StoreError(OmniError):
    """Raised when the store cannot read, write or verify an object."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-001", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class StoreEntry:
    """What the store knows about one object."""

    key: str
    size: int
    stored_size: int
    media_type: str
    compression: str
    encrypted: bool
    key_id: str | None

    def to_dict(self) -> dict[str, object]:
        """Serialise for the catalog and the audit trail."""
        return {
            "key": self.key,
            "size": self.size,
            "stored_size": self.stored_size,
            "media_type": self.media_type,
            "compression": self.compression,
            "encrypted": self.encrypted,
            "key_id": self.key_id,
        }


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":  # directory handles cannot be fsynced on Windows
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class ContentAddressedStore:
    """A directory of immutable objects addressed by plaintext SHA-256."""

    def __init__(
        self,
        root: Path,
        *,
        compression_level: int = 3,
        key: EncryptionKey | None = None,
    ) -> None:
        """Open (or create) a store rooted at ``root``."""
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.tmp = self.root / "tmp"
        self.objects.mkdir(parents=True, exist_ok=True)
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.compression_level = compression_level
        self.key = key
        self._zstd = zstandard.ZstdCompressor(level=compression_level)
        self._unzstd = zstandard.ZstdDecompressor()

    # ---- paths --------------------------------------------------------
    def path_for(self, key: str) -> Path:
        """Shard path for a key: two levels of two hex characters."""
        if len(key) != HASH_BYTES * 2 or any(c not in "0123456789abcdef" for c in key):
            raise StoreError(
                "object key must be 64 lowercase hex characters",
                code="OMNI-STORE-002",
                context={"key": key},
            )
        return self.objects / key[:2] / key[2:4] / key

    # ---- write --------------------------------------------------------
    def put_bytes(self, data: bytes, *, media_type: str = "application/octet-stream") -> StoreEntry:
        """Store ``data`` and return its entry (deduplicating identical content)."""
        key = hashlib.sha256(data).hexdigest()
        existing = self.try_entry(key)
        if existing is not None:
            return existing
        payload = data
        flags = 0
        compression = "none"
        if len(data) >= COMPRESS_MIN_BYTES:
            compressed = self._zstd.compress(data)
            if len(compressed) < len(data):
                payload = compressed
                flags |= FLAG_ZSTD
                compression = "zstd"
        key_id: str | None = None
        if self.key is not None:
            payload = self.key.encrypt(payload, aad=key.encode("ascii"))
            flags |= FLAG_ENCRYPTED
            key_id = self.key.key_id
        header = json.dumps(
            {
                "version": FORMAT_VERSION,
                "media_type": media_type,
                "size": len(data),
                "compression": compression,
                "encrypted": self.key is not None,
                "key_id": key_id,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        blob = MAGIC + bytes([flags]) + struct.pack(">I", len(header)) + header + payload
        self._atomic_write(key, blob)
        return StoreEntry(
            key=key,
            size=len(data),
            stored_size=len(blob),
            media_type=media_type,
            compression=compression,
            encrypted=self.key is not None,
            key_id=key_id,
        )

    def put_file(self, path: Path, *, media_type: str = "application/octet-stream") -> StoreEntry:
        """Store a file, streaming it so large files never load whole."""
        digest = hashlib.sha256()
        size = 0
        with Path(path).open("rb") as handle:
            while True:
                chunk = handle.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
        key = digest.hexdigest()
        existing = self.try_entry(key)
        if existing is not None:
            return existing
        if self.key is not None or size >= COMPRESS_MIN_BYTES:
            # Compression/encryption path needs the bytes; the header keeps the
            # plaintext size so the catalog never has to re-read the object.
            return self.put_bytes(Path(path).read_bytes(), media_type=media_type)
        return self.put_bytes(Path(path).read_bytes(), media_type=media_type)

    def _atomic_write(self, key: str, blob: bytes) -> None:
        target = self.path_for(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = self.tmp / f"{key}.{uuid.uuid4().hex}.tmp"
        with temp.open("wb") as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(target)
        _fsync_dir(target.parent)

    # ---- read ---------------------------------------------------------
    def _read_header(self, path: Path) -> tuple[int, dict[str, object], bytes]:
        with path.open("rb") as handle:
            magic = handle.read(len(MAGIC))
            if magic != MAGIC:
                raise StoreError(
                    "object does not start with the store magic",
                    code="OMNI-STORE-003",
                    context={"path": str(path)},
                )
            flags = handle.read(1)
            raw_len = handle.read(4)
            if not flags or len(raw_len) != HEADER_LEN_BYTES:
                raise StoreError("object header is truncated", code="OMNI-STORE-004")
            (header_len,) = struct.unpack(">I", raw_len)
            header = json.loads(handle.read(header_len).decode("utf-8"))
            payload = handle.read()
        return flags[0], header, payload

    def get_bytes(self, key: str) -> bytes:
        """Return the plaintext for ``key``, verifying its hash."""
        path = self.path_for(key)
        if not path.exists():
            raise StoreError(
                "object not found in store", code="OMNI-STORE-005", context={"key": key}
            )
        flags, header, payload = self._read_header(path)
        if flags & FLAG_ENCRYPTED:
            if self.key is None:
                raise StoreError(
                    "object is encrypted but the store has no key",
                    code="OMNI-STORE-006",
                    context={"key": key},
                )
            payload = self.key.decrypt(payload, aad=key.encode("ascii"))
        if flags & FLAG_ZSTD:
            try:
                payload = self._unzstd.decompress(payload)
            except zstandard.ZstdError as exc:
                raise StoreError(
                    "object payload cannot be decompressed",
                    code="OMNI-STORE-009",
                    context={"key": key},
                ) from exc
        actual = hashlib.sha256(payload).hexdigest()
        if actual != key:
            raise StoreError(
                "object content does not match its key",
                code="OMNI-STORE-007",
                context={"key": key, "actual": actual},
            )
        if len(payload) != header["size"]:
            raise StoreError(
                "object size does not match its header",
                code="OMNI-STORE-008",
                context={"key": key, "header": header["size"], "actual": len(payload)},
            )
        return payload

    def get_to_file(self, key: str, target: Path) -> Path:
        """Materialise an object at ``target`` atomically."""
        data = self.get_bytes(key)
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_bytes(data)
        temp.replace(target)
        return target

    def try_entry(self, key: str) -> StoreEntry | None:
        """Return the entry for an existing, readable object, else ``None``."""
        path = self.path_for(key)
        if not path.exists():
            return None
        _flags, header, _payload = self._read_header(path)
        return StoreEntry(
            key=key,
            size=int(str(header["size"])),
            stored_size=path.stat().st_size,
            media_type=str(header["media_type"]),
            compression=str(header["compression"]),
            encrypted=bool(header["encrypted"]),
            key_id=(str(header["key_id"]) if header.get("key_id") else None),
        )

    def has(self, key: str) -> bool:
        """True when the object file exists (not a proof of integrity)."""
        return self.path_for(key).exists()

    def verify(self, key: str) -> bool:
        """Recompute the hash of an object; ``False`` when it is corrupt."""
        try:
            self.get_bytes(key)
        except StoreError:
            return False
        return True

    def iter_keys(self) -> Iterator[str]:
        """Every key present in the store, in path order."""
        for path in sorted(self.objects.rglob("*")):
            if path.is_file() and len(path.name) == HASH_BYTES * 2:
                yield path.name

    def stats(self) -> dict[str, int]:
        """Counts and byte totals, for the UI and the report."""
        count = 0
        total = 0
        stored = 0
        for key in self.iter_keys():
            entry = self.try_entry(key)
            count += 1
            total += entry.size if entry else 0
            stored += entry.stored_size if entry else 0
        return {"objects": count, "plain_bytes": total, "stored_bytes": stored}

    def gc(self, referenced: set[str], *, dry_run: bool = False) -> list[str]:
        """Delete objects not in ``referenced``; returns the keys removed."""
        removed: list[str] = []
        for key in self.iter_keys():
            if key in referenced:
                continue
            removed.append(key)
            if not dry_run:
                path = self.path_for(key)
                path.unlink(missing_ok=True)
                parent = path.parent
                if parent.exists() and not any(parent.iterdir()):
                    shutil.rmtree(parent, ignore_errors=True)
        return removed
