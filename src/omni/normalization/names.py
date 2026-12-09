"""Names and addresses: a key to match on, and the display form kept as written.

Nothing here decides that two records are the same person. It produces the key
the matching policy compares, and it keeps the honorific, the building number
and the original text, because those are evidence a reviewer may need. The
normalizer never guesses a gender, a religion, a nationality, or which part of
an Arabic name is the given name: the order differs between Egypt, the Gulf and
the Maghreb, and a guess there is a silent error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from omni.normalization.text import key_steps
from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import (
    ADDRESS_ABBREVIATIONS,
    HONORIFICS,
    normalize_address,
    normalize_digits,
    normalize_name,
)

_SPACES: re.Pattern[str] = re.compile(r"\s+")
_BUILDING: re.Pattern[str] = re.compile(r"(?:رقم|no\.?|#)\s*(\d+)")


def _collapse(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _strip_honorific(text: str) -> str:
    parts = text.split(" ")
    if not parts:
        return text
    first = parts[0].strip(".").lower()
    if first in HONORIFICS or parts[0] in HONORIFICS:
        return " ".join(parts[1:]).strip()
    return text


def _expand_abbreviation(text: str) -> str:
    for abbreviation, expansion in sorted(
        ADDRESS_ABBREVIATIONS.items(), key=lambda item: -len(item[0])
    ):
        if text.startswith(abbreviation):
            return expansion + text[len(abbreviation) :]
    return text


def _strip_punctuation(text: str) -> str:
    return re.sub(r"[^\w\s\-/]", " ", text)


@dataclass(frozen=True, slots=True)
class NameNormalization:
    """A name as written, the honorific split off, and the matching key."""

    original: str
    display: str
    key: str
    honorific: str
    trace: NormalizationTrace

    def explain_ar(self) -> str:
        """The Arabic explanation of what was folded and what was kept."""
        lines = []
        if self.honorific:
            lines.append(f"فُصل اللقب «{self.honorific}» عن الاسم وحُفظ بجانبه.")
        lines.append(self.trace.explain_ar())
        return "\n".join(line for line in lines if line)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "display": self.display,
            "key": self.key,
            "honorific": self.honorific,
            "trace": self.trace.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class AddressNormalization:
    """An address as written, its key, and the building number when present."""

    original: str
    display: str
    key: str
    building_number: str | None
    trace: NormalizationTrace

    def explain_ar(self) -> str:
        """The Arabic explanation of the expansion and the number split."""
        lines = []
        if self.building_number:
            lines.append(f"رقم المبنى {self.building_number} فُصل في حقله.")
        lines.append(self.trace.explain_ar())
        return "\n".join(line for line in lines if line)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "display": self.display,
            "key": self.key,
            "building_number": self.building_number,
            "trace": self.trace.to_dict(),
        }


def read_name(value: str) -> NameNormalization:
    """Normalize a person or company name, keeping every decision in the trace."""
    if not isinstance(value, str):
        raise TypeError(f"read_name expects str, got {type(value).__name__}")
    normalized = normalize_name(value)
    builder = TraceBuilder(value)
    builder.apply("N-AR-12", _collapse)
    builder.apply("N-NM-01", _strip_honorific)
    for rule_id, step in key_steps():
        builder.apply(rule_id, step)
    builder.note("N-NM-02")
    return NameNormalization(
        original=value,
        display=normalized.display,
        key=normalized.key,
        honorific=normalized.honorific,
        trace=builder.finish(),
    )


def read_address(value: str) -> AddressNormalization:
    """Normalize an address, expanding abbreviations and lifting the building number."""
    if not isinstance(value, str):
        raise TypeError(f"read_address expects str, got {type(value).__name__}")
    normalized = normalize_address(value)
    builder = TraceBuilder(value)
    builder.apply("N-AR-12", _collapse)
    for rule_id, step in key_steps():
        builder.apply(rule_id, step)
    builder.apply("N-AR-10", normalize_digits)
    builder.apply("N-AD-01", _expand_abbreviation)
    builder.apply("N-AR-11", _strip_punctuation)
    builder.apply("N-AR-12", _collapse)
    builder.note("N-AD-02")
    return AddressNormalization(
        original=value,
        display=normalized.display,
        key=normalized.key,
        building_number=normalized.building_number,
        trace=builder.finish(),
    )
