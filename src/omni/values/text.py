"""Text with a language, a script and a direction.

Arabic and English live in the same cells in this platform, so a string is never
"just a string". The type records the language, detects the script, and gives the
matching key used by duplicate detection and entity resolution: a key that folds
alef forms, removes tashkeel and tatweel, and normalises Arabic-Indic digits.

Nothing here rewrites the stored text. The key is derived on demand, so the value
the user sees is always the value the source had.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from omni.core.exceptions import OmniValueError

ARABIC_BLOCK: Final[tuple[int, int]] = (0x0600, 0x06FF)
ARABIC_SUPPLEMENT: Final[tuple[int, int]] = (0x0750, 0x077F)
PRESENTATION_FORMS_A: Final[tuple[int, int]] = (0xFB50, 0xFDFF)
PRESENTATION_FORMS_B: Final[tuple[int, int]] = (0xFE70, 0xFEFF)

TASHKEEL: Final[str] = (
    "\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061a\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0670"
)
TATWEEL: Final[str] = "\u0640"
ARABIC_INDIC_DIGITS: Final[str] = "٠١٢٣٤٥٦٧٨٩"
EXTENDED_ARABIC_INDIC_DIGITS: Final[str] = "۰۱۲۳۴۵۶۷۸۹"
LATIN_DIGITS: Final[str] = "0123456789"

_BCP47_RE: Final[re.Pattern[str]] = re.compile(r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")


class Script(StrEnum):
    """Detected writing system."""

    ARABIC = "arabic"
    LATIN = "latin"
    MIXED = "mixed"
    OTHER = "other"
    EMPTY = "empty"


class Direction(StrEnum):
    """Base text direction."""

    RTL = "rtl"
    LTR = "ltr"
    NEUTRAL = "neutral"


class DigitSystem(StrEnum):
    """Digit shapes for display. Storage is always Latin digits."""

    LATIN = "latin"
    ARABIC_INDIC = "arabic_indic"
    EXTENDED_ARABIC_INDIC = "extended_arabic_indic"


_DIGIT_MAPS: Final[dict[DigitSystem, str]] = {
    DigitSystem.LATIN: LATIN_DIGITS,
    DigitSystem.ARABIC_INDIC: ARABIC_INDIC_DIGITS,
    DigitSystem.EXTENDED_ARABIC_INDIC: EXTENDED_ARABIC_INDIC_DIGITS,
}


def _is_arabic(ch: str) -> bool:
    code = ord(ch)
    return (
        ARABIC_BLOCK[0] <= code <= ARABIC_BLOCK[1]
        or ARABIC_SUPPLEMENT[0] <= code <= ARABIC_SUPPLEMENT[1]
        or PRESENTATION_FORMS_A[0] <= code <= PRESENTATION_FORMS_A[1]
        or PRESENTATION_FORMS_B[0] <= code <= PRESENTATION_FORMS_B[1]
    )


def _is_latin(ch: str) -> bool:
    return "a" <= ch.lower() <= "z"


def detect_script(text: str) -> Script:
    """Detect the dominant script of ``text``."""
    has_arabic = False
    has_latin = False
    for ch in text:
        if _is_arabic(ch):
            has_arabic = True
        elif _is_latin(ch):
            has_latin = True
    if has_arabic and has_latin:
        return Script.MIXED
    if has_arabic:
        return Script.ARABIC
    if has_latin:
        return Script.LATIN
    return Script.EMPTY if not text.strip() else Script.OTHER


def detect_direction(text: str) -> Direction:
    """Return the base direction implied by the dominant script."""
    script = detect_script(text)
    if script is Script.ARABIC:
        return Direction.RTL
    if script in {Script.LATIN, Script.MIXED}:
        return Direction.LTR if script is Script.LATIN else Direction.RTL
    return Direction.NEUTRAL


def fold_digits(text: str, target: DigitSystem = DigitSystem.LATIN) -> str:
    """Rewrite digits into ``target`` shape without touching anything else."""
    out = []
    for ch in text:
        if ch in ARABIC_INDIC_DIGITS:
            index = ARABIC_INDIC_DIGITS.index(ch)
        elif ch in EXTENDED_ARABIC_INDIC_DIGITS:
            index = EXTENDED_ARABIC_INDIC_DIGITS.index(ch)
        elif ch in LATIN_DIGITS:
            index = LATIN_DIGITS.index(ch)
        else:
            out.append(ch)
            continue
        out.append(_DIGIT_MAPS[target][index])
    return "".join(out)


NORMAL_FORMS: Final[frozenset[str]] = frozenset({"NFC", "NFD", "NFKC", "NFKD"})


def normalize_text(text: str, form: str = "NFC") -> str:
    """Unicode-normalise ``text`` (``NFC`` by default)."""
    if form not in NORMAL_FORMS:
        raise OmniValueError(
            f"unknown normalisation form {form!r}",
            code="OMNI-VAL-040",
            context={"form": form},
        )
    return unicodedata.normalize(form, text)  # type: ignore[arg-type]


_ALEF_VARIANTS: Final[dict[int, str]] = {
    0x0622: "\u0627",  # alef madda -> alef
    0x0623: "\u0627",  # alef hamza -> alef
    0x0625: "\u0627",  # alef hamza below -> alef
    0x0627: "\u0627",  # alef
}
_LETTER_FOLDS: Final[dict[str, str]] = {
    "\u0649": "\u064a",  # alef maqsura -> ya
    "\u0626": "\u064a",  # ya hamza -> ya
    "\u0624": "\u0648",  # waw hamza -> waw
    "\u0629": "\u0647",  # ta marbuta -> ha
}


def arabic_match_key(text: str) -> str:
    """Return a comparison key for Arabic/English matching.

    Folds alef variants, removes tashkeel and tatweel, folds ta-marbuta and
    alef-maqsura, maps Arabic-Indic digits to Latin, collapses whitespace and
    lowercases Latin letters. It is used for duplicate detection and entity
    resolution, never for display.
    """
    normalised = unicodedata.normalize("NFKC", text)
    out: list[str] = []
    for ch in normalised:
        if ch in TASHKEEL or ch == TATWEEL:
            continue
        code = ord(ch)
        if code in _ALEF_VARIANTS:
            out.append(_ALEF_VARIANTS[code])
            continue
        out.append(_LETTER_FOLDS.get(ch, ch))
    folded = fold_digits("".join(out), DigitSystem.LATIN)
    collapsed = re.sub(r"\s+", " ", folded).strip().lower()
    return collapsed


@dataclass(frozen=True, slots=True)
class TextValue:
    """A string with its language, script and direction."""

    text: str
    language: str = "ar"
    script: Script = field(init=False)
    direction: Direction = field(init=False)

    def __post_init__(self) -> None:
        if not _BCP47_RE.match(self.language):
            raise OmniValueError(
                f"{self.language!r} is not a BCP-47 language tag",
                code="OMNI-VAL-041",
                context={"language": self.language},
            )
        object.__setattr__(self, "script", detect_script(self.text))
        object.__setattr__(self, "direction", detect_direction(self.text))

    @property
    def length(self) -> int:
        """Number of characters."""
        return len(self.text)

    @property
    def word_count(self) -> int:
        """Number of whitespace-separated words."""
        return len(self.text.split())

    @property
    def is_empty(self) -> bool:
        """True when the text is empty or whitespace only."""
        return not self.text.strip()

    def normalized(self, form: str = "NFC") -> TextValue:
        """A copy with Unicode normalisation applied."""
        return TextValue(normalize_text(self.text, form), self.language)

    def match_key(self) -> str:
        """The comparison key (see :func:`arabic_match_key`)."""
        return arabic_match_key(self.text)

    def to_digits(self, target: DigitSystem) -> str:
        """Display text with digits in ``target`` shape."""
        return fold_digits(self.text, target)

    def __str__(self) -> str:
        return self.text
