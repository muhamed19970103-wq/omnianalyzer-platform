"""Arabic text normalization that reports every step it took.

The pipeline is ordered, and the order is part of the rule: the ligature is
folded before the standard decomposition, the standard decomposition before the
invisible characters, and the letters last, because folding a letter that still
carries a diacritic would leave the diacritic on a letter that no longer exists.

Two outputs come out of the same rules:

* ``display`` — what a person should read: the presentation forms and the
  decorative marks are gone, the letters and the digits are as they were written.
* ``key`` — the matching key: the letter variants are folded too, so that
  "أحمد" and "احمد" and "محمــد" are one string.

The key never replaces the display value. Matching uses the key; the record and
the report keep the display value and the original.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import (
    ARABIC_DIACRITICS,
    INVISIBLES,
    LETTER_TABLE,
    PUNCTUATION,
    TATWEEL,
    normalize_digits,
    strip_diacritics,
)

TextMode = Literal["key", "display"]

#: Every letter the rules engine folds, read from the engine's own table so the
#: key this layer builds and the key ``fold()`` builds can never drift apart.
_LETTER_MAP: Final[dict[str, str]] = {chr(code): target for code, target in LETTER_TABLE.items()}

#: Presentation-form ligatures of lam + alef, isolated and final shapes.
LAM_ALEF: Final[dict[str, str]] = {
    source: target for source, target in _LETTER_MAP.items() if target == "لا"
}
ALEF_FORMS: Final[dict[str, str]] = {
    source: target
    for source, target in _LETTER_MAP.items()
    if target == "ا"  # noqa: RUF001 - the Arabic letter is the point of the table
}
TAA_MARBUTA: Final[dict[str, str]] = {
    source: target
    for source, target in _LETTER_MAP.items()
    if target == "ه"  # noqa: RUF001 - the Arabic letter is the point of the table
}
ALEF_MAQSURA: Final[dict[str, str]] = {
    source: target for source, target in _LETTER_MAP.items() if source in {"ى", "ﻯ", "ﻰ"}
}
HAMZA_CARRIERS: Final[dict[str, str]] = {
    source: target for source, target in _LETTER_MAP.items() if source in {"ئ", "ؤ"}
}
PERSIAN_LETTERS: Final[dict[str, str]] = {
    source: target for source, target in _LETTER_MAP.items() if source in {"ی", "ک"}
}

_SPACES: Final[re.Pattern[str]] = re.compile(r"\s+")


def _translate(table: dict[str, str]) -> Callable[[str], str]:
    """Build a step function from a character map."""
    mapping = str.maketrans(table)
    return lambda text: text.translate(mapping)


def _collapse(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _key_steps() -> tuple[tuple[str, Callable[[str], str]], ...]:
    """The rules of the matching key, in the order they run."""
    return (
        ("N-AR-09", _translate(LAM_ALEF)),
        ("N-AR-01", lambda text: unicodedata.normalize("NFKC", text)),
        ("N-AR-02", lambda text: INVISIBLES.sub("", text)),
        ("N-AR-03", lambda text: text.replace(TATWEEL, "")),
        ("N-AR-04", strip_diacritics),
        ("N-AR-10", normalize_digits),
        ("N-AR-05", _translate(ALEF_FORMS)),
        ("N-AR-06", _translate(TAA_MARBUTA)),
        ("N-AR-07", _translate(ALEF_MAQSURA)),
        ("N-AR-08", _translate(HAMZA_CARRIERS)),
        ("N-AR-13", _translate(PERSIAN_LETTERS)),
        ("N-AR-11", lambda text: text.translate(PUNCTUATION)),
        ("N-AR-12", _collapse),
    )


def _display_steps() -> tuple[tuple[str, Callable[[str], str]], ...]:
    """The rules of the display form: nothing that changes a letter or a digit."""
    return (
        ("N-AR-09", _translate(LAM_ALEF)),
        ("N-AR-01", lambda text: unicodedata.normalize("NFKC", text)),
        ("N-AR-02", lambda text: INVISIBLES.sub("", text)),
        ("N-AR-03", lambda text: text.replace(TATWEEL, "")),
        ("N-AR-04", strip_diacritics),
        ("N-AR-12", _collapse),
    )


def folded_letters() -> frozenset[str]:
    """Every character the key folds, for the parity test against the engine."""
    return frozenset(_LETTER_MAP)


def key_steps() -> tuple[tuple[str, Callable[[str], str]], ...]:
    """The key rules in order, for a caller that builds its own trace."""
    return _key_steps()


def display_steps() -> tuple[tuple[str, Callable[[str], str]], ...]:
    """The display rules in order, for a caller that builds its own trace."""
    return _display_steps()


@dataclass(frozen=True, slots=True)
class NormalizedText:
    """A text value, the form to show, the key to match on, and the trail."""

    original: str
    display: str
    key: str
    trace: NormalizationTrace
    mode: TextMode = "key"

    @property
    def result(self) -> str:
        """The value in the mode that was asked for."""
        return self.key if self.mode == "key" else self.display

    def explain_ar(self) -> str:
        """The Arabic explanation of what happened to this value."""
        return self.trace.explain_ar()

    def to_dict(self) -> dict[str, object]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "display": self.display,
            "key": self.key,
            "mode": self.mode,
            "trace": self.trace.to_dict(),
        }


def normalize_arabic_text(value: str, *, mode: TextMode = "key") -> NormalizedText:
    """Normalize Arabic text and keep the trail of every rule that ran."""
    if not isinstance(value, str):
        raise TypeError(f"normalize_arabic_text expects str, got {type(value).__name__}")
    key_builder = TraceBuilder(value)
    for rule_id, step in _key_steps():
        key_builder.apply(rule_id, step)
    key_trace = key_builder.finish()

    display_builder = TraceBuilder(value)
    for rule_id, step in _display_steps():
        display_builder.apply(rule_id, step)
    display_trace = display_builder.finish()

    return NormalizedText(
        original=value,
        display=display_trace.result,
        key=key_trace.result,
        trace=key_trace if mode == "key" else display_trace,
        mode=mode,
    )


def text_key(value: str) -> str:
    """The matching key of a text value, without the surrounding record."""
    return normalize_arabic_text(value, mode="key").key


def has_diacritics(value: str) -> bool:
    """True when the text carries a diacritic, which is worth telling the user."""
    return ARABIC_DIACRITICS.search(value) is not None


def has_arabic(value: str) -> bool:
    """True when the text contains an Arabic letter, which decides RTL layout."""
    return any("\u0600" <= char <= "\u06ff" for char in value)
