"""Encoding detection for text sources.

Order of evidence, strongest first: byte-order mark, strict UTF-8, then a
statistical detector (``charset-normalizer``), then an Arabic-specific sanity
check for legacy Windows code pages. A wrong encoding silently corrupts Arabic
text, so the result always carries the method that produced it and a confidence,
and the ingest report records both.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from omni.core.exceptions import OmniError

BOMS: Final[tuple[tuple[bytes, str], ...]] = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32-le"),
    (b"\x00\x00\xfe\xff", "utf-32-be"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)

#: Code pages a Windows user in the region plausibly still has on disk.
LEGACY_CANDIDATES: Final[tuple[str, ...]] = ("cp1256", "cp1252", "cp1250", "cp1251")

ARABIC_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)


class EncodingError(OmniError):
    """Raised when bytes cannot be decoded with a defensible encoding."""

    def __init__(
        self, message: str, *, code: str = "OMNI-ING-010", context: dict[str, object] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class EncodingGuess:
    """One decoding decision and the evidence behind it."""

    encoding: str
    confidence: float
    method: str
    bom: bool = False

    def to_dict(self) -> dict[str, object]:
        """Serialise for the report."""
        return {
            "encoding": self.encoding,
            "confidence": round(self.confidence, 3),
            "method": self.method,
            "bom": self.bom,
        }


def _arabic_ratio(text: str) -> float:
    letters = [ch for ch in text if not ch.isspace()]
    if not letters:
        return 0.0
    arabic = sum(1 for ch in letters if any(lo <= ord(ch) <= hi for lo, hi in ARABIC_RANGES))
    return arabic / len(letters)


def detect_encoding(data: bytes) -> EncodingGuess:
    """Detect the encoding of ``data``."""
    for bom, encoding in BOMS:
        if data.startswith(bom):
            return EncodingGuess(encoding=encoding, confidence=1.0, method="bom", bom=True)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        return EncodingGuess(encoding="utf-8", confidence=1.0, method="utf8-strict")

    from charset_normalizer import from_bytes

    best = from_bytes(data).best()
    if best is not None and best.encoding:
        confidence = max(0.5, min(0.99, 1 - float(best.percent_chaos) / 100))
        # A statistical detector happily reports cp1252 for Arabic cp1256 bytes
        # because both decode without error; prefer the candidate that produces
        # actual Arabic letters when the bytes look like Arabic text.
        sample = data[: 64 * 1024]
        best_arabic = 0.0
        best_legacy: tuple[str, float] | None = None
        for candidate in LEGACY_CANDIDATES:
            try:
                decoded = sample.decode(candidate)
            except UnicodeDecodeError:
                continue
            ratio = _arabic_ratio(decoded)
            if ratio > best_arabic:
                best_arabic = ratio
                best_legacy = (candidate, ratio)
        if best_legacy is not None and best_arabic >= 0.2:
            return EncodingGuess(
                encoding=best_legacy[0],
                confidence=min(0.99, 0.6 + best_arabic / 2),
                method="arabic-heuristic",
            )
        return EncodingGuess(
            encoding=best.encoding, confidence=max(0.3, confidence), method="charset-normalizer"
        )
    for candidate in LEGACY_CANDIDATES:
        try:
            data.decode(candidate)
        except UnicodeDecodeError:
            continue
        return EncodingGuess(encoding=candidate, confidence=0.4, method="legacy-fallback")
    raise EncodingError(
        "cannot decode the source with any supported encoding",
        code="OMNI-ING-011",
        context={"bytes": len(data)},
    )


def decode_text(data: bytes, *, encoding: str | None = None) -> tuple[str, EncodingGuess]:
    """Decode ``data``, honouring an explicit encoding when the caller has one."""
    if encoding is not None:
        try:
            return data.decode(encoding), EncodingGuess(
                encoding=encoding, confidence=1.0, method="explicit"
            )
        except (UnicodeDecodeError, LookupError) as exc:
            raise EncodingError(
                f"the declared encoding {encoding!r} cannot decode this file",
                code="OMNI-ING-012",
                context={"encoding": encoding},
            ) from exc
    guess = detect_encoding(data)
    try:
        return data.decode(guess.encoding), guess
    except UnicodeDecodeError as exc:  # pragma: no cover - detector chose badly
        raise EncodingError(
            f"detected encoding {guess.encoding!r} failed to decode the whole file",
            code="OMNI-ING-013",
            context={"encoding": guess.encoding},
        ) from exc
