"""Password-protected workbooks.

The rule: never guess a password, never brute force, never silently skip. When a
file is encrypted the engine raises a clear, typed refusal that names the file
and says a password is required. If the caller supplies a password, the file is
decrypted **in memory** with ``msoffcrypto-tool`` into a temporary file inside the
project's scratch directory, read, and the temporary copy is deleted immediately.
"""

from __future__ import annotations

import io
import tempfile
from dataclasses import dataclass
from pathlib import Path

from omni.core.exceptions import OmniError

SUPPORTED_METHODS = ("aes", "rc4", "xor")


class ProtectionError(OmniError):
    """Raised when an encrypted file needs a password or the password is wrong."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-030", context: dict[str, object] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class UnlockResult:
    """Outcome of an unlock attempt."""

    path: Path
    method: str
    temporary: bool = True

    def cleanup(self) -> None:
        """Remove the decrypted temporary copy."""
        if self.temporary:
            self.path.unlink(missing_ok=True)


def is_encrypted(data: bytes) -> bool:
    """True when the bytes are an encrypted OLE container (Office agile/standard)."""
    if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return False
    try:
        import olefile

        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            names = {"/".join(entry) for entry in ole.listdir()}
    except Exception:
        return False
    return any("EncryptedPackage" in name for name in names)


def unlock(
    data: bytes, password: str, *, workdir: Path, filename: str = "unlocked.bin"
) -> UnlockResult:
    """Decrypt ``data`` with ``password`` into a temporary file and return its path."""
    import msoffcrypto

    if not password:
        raise ProtectionError(
            "the file is encrypted and an empty password was supplied",
            code="OMNI-ING-031",
            context={"file": filename},
        )
    workdir.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(dir=workdir)) / filename
    try:
        office = msoffcrypto.OfficeFile(io.BytesIO(data))
        if not getattr(office, "is_encrypted", lambda: False)():
            raise ProtectionError(
                "the file is not actually encrypted",
                code="OMNI-ING-032",
                context={"file": filename},
            )
        with target.open("wb") as handle:
            office.load_key(password=password)
            office.decrypt(handle)
    except ProtectionError:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise ProtectionError(
            "the supplied password did not open the file",
            code="OMNI-ING-033",
            context={"file": filename, "reason": type(exc).__name__},
        ) from exc
    return UnlockResult(path=target, method="msoffcrypto")
