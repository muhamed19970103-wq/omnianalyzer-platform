"""Format sniffing from bytes, not from the file extension.

A file called ``report.xlsx`` may be a CSV, a legacy ``.xls``, an encrypted OLE
container or a truncated download. The decision is made from magic bytes and the
presence of well-known parts inside the container, and the extension is only
used as a tie-breaker for text formats.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from typing import Final

from omni.core.exceptions import OmniError
from omni.ingest.models import SourceFormat

ZIP_MAGIC: Final[bytes] = b"PK\x03\x04"
OLE_MAGIC: Final[bytes] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ODS_MIMETYPE: Final[bytes] = b"application/vnd.oasis.opendocument.spreadsheet"


class SniffError(OmniError):
    """Raised when a file is too damaged to identify."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-020", context: dict[str, object] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class SniffResult:
    """Detected container plus the evidence used."""

    format: SourceFormat
    evidence: str
    encrypted: bool = False
    parts: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Serialise for the report."""
        return {
            "format": self.format.value,
            "evidence": self.evidence,
            "encrypted": self.encrypted,
            "parts": list(self.parts),
        }


def _zip_parts(data: bytes) -> tuple[str, ...]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return tuple(sorted(archive.namelist()))
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, ValueError):
        # A mutated or truncated container can declare an extraction version or
        # an encoding this interpreter does not implement; that is a damaged
        # file, not a crash.
        return ()


def _ole_parts(data: bytes) -> tuple[str, ...]:
    try:
        import olefile

        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            return tuple("/".join(entry) for entry in ole.listdir())
    except Exception:
        return ()


def _text_delimiter(sample: str) -> tuple[SourceFormat, str]:
    lines = [line for line in sample.splitlines() if line.strip()][:20]
    if not lines:
        return SourceFormat.UNKNOWN, "no non-empty lines"
    scores: dict[str, int] = {}
    for delimiter in (",", ";", "\t", "|"):
        counts = {line.count(delimiter) for line in lines}
        if len(counts) == 1 and counts.pop() > 0:
            scores[delimiter] = len(lines)
    if not scores:
        return SourceFormat.UNKNOWN, "no consistent delimiter"
    best = max(scores, key=lambda key: scores[key])
    return (
        SourceFormat.TSV if best == "\t" else SourceFormat.CSV
    ), f"consistent delimiter {best!r}"


def sniff(data: bytes, *, filename: str | None = None) -> SniffResult:
    """Identify the container format of ``data``."""
    if not data:
        raise SniffError("file is empty", code="OMNI-ING-021")
    suffix = (filename or "").lower().rsplit(".", 1)[-1] if filename and "." in filename else ""

    if data.startswith(OLE_MAGIC):
        parts = _ole_parts(data)
        if any("EncryptedPackage" in part for part in parts):
            return SniffResult(
                format=SourceFormat.XLSX if suffix in {"xlsx", "xlsm"} else SourceFormat.XLS,
                evidence="OLE container with EncryptedPackage",
                encrypted=True,
                parts=parts,
            )
        if any(
            part.lower().endswith("workbook") or part.lower().endswith("book") for part in parts
        ):
            return SniffResult(format=SourceFormat.XLS, evidence="OLE workbook stream", parts=parts)
        return SniffResult(format=SourceFormat.XLS, evidence="OLE container", parts=parts)

    if data.startswith(ZIP_MAGIC):
        parts = _zip_parts(data)
        if not parts:
            raise SniffError("zip container is damaged", code="OMNI-ING-022")
        names = set(parts)
        if "mimetype" in names:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    if archive.read("mimetype").strip() == ODS_MIMETYPE:
                        return SniffResult(SourceFormat.ODS, "ODS mimetype part", parts=parts)
            except (KeyError, zipfile.BadZipFile):  # pragma: no cover - defensive
                pass
        if any(name.startswith("xl/") for name in names):
            if any(name.endswith("vbaProject.bin") for name in names):
                return SniffResult(SourceFormat.XLSM, "xl/ parts with vbaProject.bin", parts=parts)
            if "xl/workbook.bin" in names:
                return SniffResult(SourceFormat.XLSB, "xl/workbook.bin", parts=parts)
            return SniffResult(SourceFormat.XLSX, "xl/workbook.xml", parts=parts)
        if any(name.startswith("xl/") is False and name.endswith(".bin") for name in names):
            return SniffResult(SourceFormat.UNKNOWN, "zip without a spreadsheet part", parts=parts)
        return SniffResult(SourceFormat.UNKNOWN, "zip container without xl/ parts", parts=parts)

    # Anything else is text: decide between CSV/TSV by delimiter consistency.
    # Binary garbage reaches this branch whenever a container loses its magic
    # bytes (a truncated download, a zeroed first sector). Decoding it as text
    # and then parsing it as CSV produces nonsense rows, so it is refused here.
    sample = data[: 64 * 1024]
    if b"\x00" in sample:
        raise SniffError(
            "file is binary but is not a workbook container (NUL bytes present)",
            code="OMNI-ING-024",
            context={"bytes": len(data)},
        )
    from omni.ingest.encoding import decode_text

    try:
        text, guess = decode_text(data[: 256 * 1024])
    except OmniError:
        raise SniffError(
            "file is neither a workbook container nor decodable text", code="OMNI-ING-023"
        ) from None
    fmt, evidence = _text_delimiter(text)
    if fmt is SourceFormat.UNKNOWN and suffix in {"csv", "tsv", "txt"}:
        fmt = SourceFormat.TSV if suffix == "tsv" else SourceFormat.CSV
        evidence = f"extension .{suffix} with no consistent delimiter"
    return SniffResult(fmt, f"{evidence} ({guess.method})")
