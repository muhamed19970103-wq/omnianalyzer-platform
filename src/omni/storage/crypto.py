"""Encryption at rest: AES-256-GCM with a versioned container format.

The format is deliberately boring and explicit:

* single-shot values use :meth:`EncryptionKey.encrypt`, one nonce per value;
* files use :func:`encrypt_stream`, which frames the file into fixed-size
  chunks so a 10 GB file never has to fit in memory, and binds the chunk index
  as additional authenticated data so chunks cannot be reordered or dropped.

Every failure mode (wrong key, truncated file, tampered byte, reordered chunk)
raises :class:`OmniCryptoError`; nothing is ever decrypted "best effort".
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from omni.core.exceptions import OmniError
from omni.storage.keyprotect import SCHEME_DPAPI, SCHEME_PLAIN, active_scheme, unwrap, wrap

KEY_BYTES: Final[int] = 32
NONCE_BYTES: Final[int] = 12
TAG_BYTES: Final[int] = 16
SALT_BYTES: Final[int] = 16
STREAM_MAGIC: Final[bytes] = b"OMNIFLE1"
STREAM_VERSION: Final[int] = 1
DEFAULT_CHUNK: Final[int] = 4 * 1024 * 1024
KEYFILE_VERSION: Final[int] = 1
MIN_PASSPHRASE: Final[int] = 8
HEADER_LEN_BYTES: Final[int] = 4


class OmniCryptoError(OmniError):
    """Raised when encrypted bytes cannot be authenticated or decrypted."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-010", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class EncryptionKey:
    """A 256-bit AES-GCM key with a stable short identifier."""

    raw: bytes
    key_id: str

    def __post_init__(self) -> None:
        """Reject a key of the wrong length at construction time."""
        if len(self.raw) != KEY_BYTES:
            raise OmniCryptoError(
                f"encryption key must be {KEY_BYTES} bytes, got {len(self.raw)}",
                code="OMNI-STORE-011",
            )

    @classmethod
    def generate(cls) -> EncryptionKey:
        """Create a fresh random key."""
        return cls.from_raw(secrets.token_bytes(KEY_BYTES))

    @classmethod
    def from_raw(cls, raw: bytes) -> EncryptionKey:
        """Wrap raw key bytes and derive the identifier from them."""
        return cls(raw=raw, key_id=hashlib.sha256(raw).hexdigest()[:16])

    @classmethod
    def from_passphrase(
        cls, passphrase: str, *, salt: bytes | None = None, n: int = 2**14, r: int = 8, p: int = 1
    ) -> tuple[EncryptionKey, bytes]:
        """Derive a key from a passphrase with scrypt; returns key and salt."""
        if len(passphrase) < MIN_PASSPHRASE:
            raise OmniCryptoError(
                "passphrase must be at least 8 characters",
                code="OMNI-STORE-012",
            )
        used_salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
        kdf = Scrypt(salt=used_salt, length=KEY_BYTES, n=n, r=r, p=p)
        return cls.from_raw(kdf.derive(passphrase.encode("utf-8"))), used_salt

    def encrypt(self, plaintext: bytes, *, aad: bytes = b"") -> bytes:
        """Encrypt one value: ``key_id`` + nonce + ciphertext+tag."""
        nonce = secrets.token_bytes(NONCE_BYTES)
        sealed = AESGCM(self.raw).encrypt(nonce, plaintext, aad)
        return self.key_id.encode("ascii") + nonce + sealed

    def decrypt(self, blob: bytes, *, aad: bytes = b"") -> bytes:
        """Authenticate and decrypt one value produced by :meth:`encrypt`."""
        if len(blob) < len(self.key_id) + NONCE_BYTES + TAG_BYTES:
            raise OmniCryptoError("ciphertext is truncated", code="OMNI-STORE-013")
        key_id = blob[: len(self.key_id)].decode("ascii", "replace")
        if key_id != self.key_id:
            raise OmniCryptoError(
                "ciphertext was encrypted with a different key",
                code="OMNI-STORE-014",
                context={"expected": self.key_id, "found": key_id},
            )
        nonce = blob[len(self.key_id) : len(self.key_id) + NONCE_BYTES]
        sealed = blob[len(self.key_id) + NONCE_BYTES :]
        try:
            return AESGCM(self.raw).decrypt(nonce, sealed, aad)
        except InvalidTag as exc:
            raise OmniCryptoError(
                "authentication failed: wrong key or tampered data",
                code="OMNI-STORE-015",
            ) from exc

    def save(self, path: Path) -> None:
        """Write the key to a JSON keyfile readable only by the owner."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {"version": KEYFILE_VERSION, "key_id": self.key_id}
        payload.update(wrap(self.raw))
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, indent=2))
            handle.flush()
            # This file is the key. A rename that reaches the directory entry while
            # the bytes are still in the page cache leaves a project that cannot be
            # opened after a power cut, so the bytes go to the disk first.
            os.fsync(handle.fileno())
        tmp.chmod(0o600)
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> EncryptionKey:
        """Read a keyfile written by :meth:`save`."""
        data = cls._read_keyfile(path)
        if data.get("version") != KEYFILE_VERSION:
            raise OmniCryptoError(
                "unsupported keyfile version",
                code="OMNI-STORE-016",
                context={"version": data.get("version")},
            )
        if "blob" in data and "scheme" in data:
            raw = unwrap(data)
        elif "key" in data:
            # A keyfile written before the key was wrapped: the AES key sat in
            # plain base64 next to the data. It still opens, and Project.open
            # rewrites it wrapped when this machine can wrap.
            raw = base64.b64decode(data["key"])
        else:
            raise OmniCryptoError("keyfile holds no key material", code="OMNI-STORE-016")
        key = cls.from_raw(raw)
        if key.key_id != data.get("key_id"):
            raise OmniCryptoError("keyfile is corrupted: key_id mismatch", code="OMNI-STORE-017")
        return key

    @staticmethod
    def _read_keyfile(path: Path) -> dict[str, Any]:
        """Read a keyfile, turning a missing or torn file into a named error.

        A truncated keyfile used to raise ``JSONDecodeError`` out of ``Project.open``,
        which reads as a crash rather than "this key file is damaged".
        """
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise OmniCryptoError(
                f"cannot read the keyfile at {path}: {exc}",
                code="OMNI-STORE-020",
                context={"path": str(path)},
            ) from exc
        except json.JSONDecodeError as exc:
            raise OmniCryptoError(
                "the keyfile is not valid JSON: it was truncated or overwritten",
                code="OMNI-STORE-021",
                context={"path": str(path), "position": exc.pos},
            ) from exc
        if not isinstance(data, dict):
            raise OmniCryptoError(
                "the keyfile does not hold a JSON object",
                code="OMNI-STORE-021",
                context={"path": str(path)},
            )
        return data

    @classmethod
    def keyfile_scheme(cls, path: Path) -> str:
        """Return the protection scheme of a keyfile on disk, or ``legacy-v1``."""
        data = cls._read_keyfile(path)
        scheme = data.get("scheme")
        if isinstance(scheme, str) and scheme:
            return scheme
        return "legacy-v1"

    @classmethod
    def migrate_keyfile(cls, path: Path) -> str | None:
        """Rewrite a keyfile so its key is wrapped, keeping the same raw key.

        Returns the new scheme, or ``None`` when the file was already wrapped or
        this machine has nothing to wrap with. The raw key does not change, so
        every object already encrypted with it keeps decrypting.
        """
        if cls.keyfile_scheme(path) == SCHEME_DPAPI:
            return None
        if active_scheme() == SCHEME_PLAIN:
            return None
        key = cls.load(path)
        key.save(path)
        return cls.keyfile_scheme(path)


def _write_chunk(out: BinaryIO, key: EncryptionKey, index: int, chunk: bytes) -> None:
    nonce = secrets.token_bytes(NONCE_BYTES)
    aad = struct.pack(">Q", index)
    sealed = AESGCM(key.raw).encrypt(nonce, chunk, aad)
    out.write(struct.pack(">I", len(sealed)))
    out.write(nonce)
    out.write(sealed)


def encrypt_stream(
    source: Path,
    target: Path,
    key: EncryptionKey,
    *,
    chunk_size: int = DEFAULT_CHUNK,
) -> int:
    """Encrypt a file chunk by chunk; returns the number of chunks written."""
    if chunk_size < 64 * 1024:
        raise OmniCryptoError("chunk size must be at least 64 KiB", code="OMNI-STORE-018")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    chunks = 0
    with source.open("rb") as src, tmp.open("wb") as out:
        header = json.dumps(
            {"version": STREAM_VERSION, "key_id": key.key_id, "chunk_size": chunk_size},
            separators=(",", ":"),
        ).encode("utf-8")
        out.write(STREAM_MAGIC)
        out.write(struct.pack(">I", len(header)))
        out.write(header)
        while True:
            chunk = src.read(chunk_size)
            if not chunk:
                break
            _write_chunk(out, key, chunks, chunk)
            chunks += 1
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(target)
    return chunks


def decrypt_stream(source: Path, target: Path, key: EncryptionKey) -> int:
    """Decrypt a file written by :func:`encrypt_stream`; returns chunks read."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    chunks = 0
    with source.open("rb") as src, tmp.open("wb") as out:
        magic = src.read(len(STREAM_MAGIC))
        if magic != STREAM_MAGIC:
            raise OmniCryptoError("not an encrypted OmniAnalyzer file", code="OMNI-STORE-019")
        raw_len = src.read(4)
        if len(raw_len) != HEADER_LEN_BYTES:
            raise OmniCryptoError("encrypted file header is truncated", code="OMNI-STORE-013")
        (header_len,) = struct.unpack(">I", raw_len)
        header = json.loads(src.read(header_len).decode("utf-8"))
        if header.get("key_id") != key.key_id:
            raise OmniCryptoError(
                "encrypted file was written with a different key",
                code="OMNI-STORE-014",
                context={"expected": key.key_id, "found": header.get("key_id")},
            )
        while True:
            raw = src.read(4)
            if not raw:
                break
            if len(raw) != HEADER_LEN_BYTES:
                raise OmniCryptoError("chunk length is truncated", code="OMNI-STORE-013")
            (sealed_len,) = struct.unpack(">I", raw)
            nonce = src.read(NONCE_BYTES)
            sealed = src.read(sealed_len)
            if len(nonce) != NONCE_BYTES or len(sealed) != sealed_len:
                raise OmniCryptoError("chunk is truncated", code="OMNI-STORE-013")
            aad = struct.pack(">Q", chunks)
            try:
                out.write(AESGCM(key.raw).decrypt(nonce, sealed, aad))
            except InvalidTag as exc:
                raise OmniCryptoError(
                    "chunk failed authentication: wrong key, tampering or reordering",
                    code="OMNI-STORE-015",
                    context={"chunk": chunks},
                ) from exc
            chunks += 1
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(target)
    return chunks
