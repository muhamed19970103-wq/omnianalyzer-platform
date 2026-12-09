"""Finding personal data in text and masking it, with a record you can audit.

Detection is a set of patterns plus a real check for each one: a card number must
pass Luhn, an Egyptian national id must encode a possible birth date, an IBAN must
pass mod-97. A pattern alone would flag any 16 digits as a card, and a masker that
cries wolf gets switched off.

The mask keeps the last few characters, which is what a support call needs, and
the record keeps only hashes and counts. That is the auditable part: given the
same input you can prove the same output was produced, without the record itself
becoming a second copy of the personal data.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import polars as pl

__all__ = [
    "Finding",
    "MaskResult",
    "MaskingRecord",
    "PiiKind",
    "detect",
    "luhn_ok",
    "mask",
    "mask_frame",
]

#: How many trailing characters a mask leaves readable.
KEEP_LAST = 4

#: A doubled Luhn digit above this is reduced by nine.
_LUHN_DOUBLE_LIMIT = 9

#: The lengths a card number may have, after the separators are removed.
_CARD_MIN = 13
_CARD_MAX = 19

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
_PHONE = re.compile(r"(?<!\d)(?:\+?20|0)?1[0125]\d{8}(?!\d)")
_NATIONAL_ID = re.compile(r"(?<!\d)[23]\d{13}(?!\d)")
_IBAN = re.compile(r"(?<!\w)EG\d{27}(?!\w)")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


class PiiKind(StrEnum):
    """The kinds of personal data this build recognises."""

    EMAIL = "email"
    EG_PHONE = "eg_phone"
    EG_NATIONAL_ID = "eg_national_id"
    EG_IBAN = "eg_iban"
    CARD = "card"


def luhn_ok(digits: str) -> bool:
    """Whether a run of digits passes the Luhn check."""
    total = 0
    for index, character in enumerate(reversed(digits)):
        value = int(character)
        if index % 2 == 1:
            value *= 2
            if value > _LUHN_DOUBLE_LIMIT:
                value -= _LUHN_DOUBLE_LIMIT
        total += value
    return total % 10 == 0


def _possible_birth_date(identifier: str) -> bool:
    """Whether an Egyptian national id's first seven digits encode a real date."""
    century = 19 if identifier[0] == "2" else 20
    year, month, day = century + int(identifier[1:3]), int(identifier[3:5]), int(identifier[5:7])
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _iban_ok(iban: str) -> bool:
    """Whether an IBAN passes mod-97, after moving its first four characters."""
    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(character, 36)) for character in rearranged)
    return int(digits) % 97 == 1


@dataclass(frozen=True)
class Finding:
    """One span of text that is personal data, by position and kind."""

    kind: PiiKind
    start: int
    end: int
    preview: str

    def to_dict(self) -> dict[str, object]:
        """The finding as plain data: never the raw value."""
        return {
            "kind": self.kind.value,
            "start": self.start,
            "end": self.end,
            "preview": self.preview,
        }


@dataclass(frozen=True)
class MaskingRecord:
    """What was masked, provable without keeping what it was."""

    input_sha256: str
    output_sha256: str
    counts: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, object]:
        """The record as plain data."""
        return {
            "input_sha256": self.input_sha256,
            "output_sha256": self.output_sha256,
            "counts": dict(self.counts),
        }


@dataclass(frozen=True)
class MaskResult:
    """The masked text, where the personal data was, and the record of the run."""

    masked: str
    findings: tuple[Finding, ...]
    record: MaskingRecord


def _masked_form(kind: PiiKind, value: str, keep_last: int) -> str:
    """The readable form of one value: an email keeps its domain, the rest keep a tail."""
    if kind is PiiKind.EMAIL:
        local, _, domain = value.partition("@")
        return f"{local[:1]}***@{domain}"
    core = value[-keep_last:] if keep_last else ""
    return f"{'*' * max(len(value) - len(core), 0)}{core}"


def detect(text: str) -> tuple[Finding, ...]:
    """Every span of personal data in ``text``, in reading order."""
    found: list[Finding] = []
    for match in _EMAIL.finditer(text):
        found.append(
            Finding(
                PiiKind.EMAIL,
                match.start(),
                match.end(),
                _masked_form(PiiKind.EMAIL, match.group(), KEEP_LAST),
            )
        )
    for match in _PHONE.finditer(text):
        found.append(
            Finding(
                PiiKind.EG_PHONE,
                match.start(),
                match.end(),
                _masked_form(PiiKind.EG_PHONE, match.group(), KEEP_LAST),
            )
        )
    for match in _NATIONAL_ID.finditer(text):
        value = match.group()
        if _possible_birth_date(value):
            found.append(
                Finding(
                    PiiKind.EG_NATIONAL_ID,
                    match.start(),
                    match.end(),
                    _masked_form(PiiKind.EG_NATIONAL_ID, value, KEEP_LAST),
                )
            )
    for match in _IBAN.finditer(text):
        if _iban_ok(match.group()):
            found.append(
                Finding(
                    PiiKind.EG_IBAN,
                    match.start(),
                    match.end(),
                    _masked_form(PiiKind.EG_IBAN, match.group(), KEEP_LAST),
                )
            )
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if _CARD_MIN <= len(digits) <= _CARD_MAX and luhn_ok(digits):
            found.append(
                Finding(
                    PiiKind.CARD,
                    match.start(),
                    match.end(),
                    _masked_form(PiiKind.CARD, match.group(), KEEP_LAST),
                )
            )
    found.sort(key=lambda item: (item.start, item.end))
    kept: list[Finding] = []
    for item in found:
        if kept and item.start < kept[-1].end:
            continue
        kept.append(item)
    return tuple(kept)


def mask(text: str, *, keep_last: int = KEEP_LAST) -> MaskResult:
    """Mask every span of personal data and record what was masked."""
    if keep_last < 0:
        raise ValueError("keep_last مش ممكن يكون سالب")
    findings = detect(text)
    pieces: list[str] = []
    cursor = 0
    for item in findings:
        pieces.append(text[cursor : item.start])
        pieces.append(_masked_form(item.kind, text[item.start : item.end], keep_last))
        cursor = item.end
    pieces.append(text[cursor:])
    masked = "".join(pieces)
    counts: dict[str, int] = {}
    for item in findings:
        counts[item.kind.value] = counts.get(item.kind.value, 0) + 1
    record = MaskingRecord(
        input_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        output_sha256=hashlib.sha256(masked.encode("utf-8")).hexdigest(),
        counts=tuple(sorted(counts.items())),
    )
    return MaskResult(masked=masked, findings=findings, record=record)


def mask_frame(
    frame: pl.DataFrame, columns: list[str] | tuple[str, ...], *, keep_last: int = KEEP_LAST
) -> tuple[pl.DataFrame, tuple[MaskingRecord, ...]]:
    """Mask the named text columns of a frame, returning one record per column."""
    missing = [name for name in columns if name not in frame.columns]
    if missing:
        raise ValueError(f"أعمدة مش موجودة: {', '.join(missing)}")
    result = frame
    records: list[MaskingRecord] = []
    for name in columns:
        values: list[str | None] = []
        texts: list[str] = []
        for value in frame[name].to_list():
            text = "" if value is None else str(value)
            texts.append(text)
            values.append(None if value is None else mask(text, keep_last=keep_last).masked)
        combined = mask("\n".join(texts), keep_last=keep_last)
        records.append(combined.record)
        result = result.with_columns(pl.Series(name, values))
    return result, tuple(records)
