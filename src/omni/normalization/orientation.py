"""Which way round a line of Arabic was read, decided by its words.

Digits do not say how they were laid out: ``٤١٠.٤٠`` and ``٠٤.٠١٤`` are both
plausible amounts. The words around them do. A line read in visual order has its
Arabic words backwards too - a word that is not in the vocabulary whose mirror
is - so the words are the primary evidence, and the number of decimal places is
only a fallback for a line that is digits alone.

Nothing is guessed: when the words are absent or split, or when the words say one
thing and the amount's shape says another, the amount is marked as needing
confirmation with both readings shown, and the person decides.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.normalization.numbers import NumberReading, read_number
from omni.normalization.reasons import message_ar
from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import INVISIBLES, fold_letters, has_arabic_indic_digits, normalize_digits

#: The rule that governs this module, from the catalogue in ``rules.py``.
RULE_ID: Final[str] = "N-NUM-08"
#: A word has to be at least this long before its mirror is evidence: two-letter
#: words are too often palindromes or noise.
MIN_WORD: Final[int] = 3
#: The share of judged words that has to be mirrored before a line counts as visual.
VISUAL_SHARE: Final[float] = 0.6
#: Three places or more cannot be an amount, so its shape settles the question alone.
IMPOSSIBLE_MONEY_PLACES: Final[int] = 3
#: The Arabic words this platform already knows: the field labels the extractor
#: looks for, plus the words every invoice and statement here carries.
LEXICON: Final[frozenset[str]] = frozenset(
    {
        "الفاتورة",
        "فاتورة",
        "رقم",
        "التاريخ",
        "تاريخ",
        "الشركة",
        "شركة",
        "اسم",
        "العميل",
        "عميل",
        "البائع",
        "المورد",
        "المجموع",
        "الفرعي",
        "الكلي",
        "الاجمالي",
        "الإجمالي",
        "الضريبة",
        "ضريبة",
        "القيمة",
        "المضافة",
        "الخصم",
        "الصافي",
        "المبلغ",
        "الرصيد",
        "الحساب",
        "الكمية",
        "السعر",
        "الوحدة",
        "البيان",
        "الوصف",
        "الايجار",
        "الرواتب",
        "المصروفات",
        "الايرادات",
        "اختبار",
        "الترتيب",
        "البصري",
        "للتوريدات",
        "للتجارة",
        "مؤسسة",
        "في",
        "من",
        "على",
        "عن",
        "الى",
        "إلى",
        "مع",
        "هذا",
        "هذه",
        "الذي",
        "التي",
        "قبل",
        "بعد",
        "ضريبي",
        "ضريبية",
        "الايصال",
        "الإيصال",
        "سعر",
        "نور",
        "النيل",
    }
)

_WORD: Final[re.Pattern[str]] = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def _fold(word: str) -> str:
    """Fold a word the way the rest of the layer does, for lexicon comparison.

    NFKC first: a PDF hands Arabic back in presentation forms, and without the
    compatibility fold every word looks unknown and the words stop being evidence.
    """
    base = unicodedata.normalize("NFKC", word)
    return fold_letters(INVISIBLES.sub("", normalize_digits(base)))


@dataclass(frozen=True, slots=True)
class LineOrientation:
    """How a line's words were laid out, and how strongly."""

    text: str
    checked: int
    mirrored: int
    verdict: str
    reason_ar: str
    trace: NormalizationTrace
    rule_id: str = RULE_ID

    @property
    def share(self) -> float:
        """The share of judged words whose mirror is the word that is known."""
        return 0.0 if not self.checked else self.mirrored / self.checked

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "text": self.text,
            "checked": self.checked,
            "mirrored": self.mirrored,
            "share": round(self.share, 3),
            "verdict": self.verdict,
            "rule_id": self.rule_id,
            "trace": self.trace.to_dict(),
        }


def read_orientation(text: str, lexicon: frozenset[str] | None = None) -> LineOrientation:
    """Judge the word order of one line: ``visual``, ``logical``, or ``unknown``.

    A word counts as evidence only when it is long enough, is not in the lexicon,
    and its mirror is. A line with no such word and at least one word in the
    lexicon is ``logical``; a line with neither is ``unknown``, which is not a
    decision.
    """
    words = _WORD.findall(text or "")
    known = lexicon if lexicon is not None else LEXICON
    checked = 0
    mirrored = 0
    for word in words:
        folded = _fold(word)
        if len(folded) < MIN_WORD:
            continue
        checked += 1
        if folded not in known and _fold(word[::-1]) in known:
            mirrored += 1
    builder = TraceBuilder(text or "")
    if checked == 0:
        return LineOrientation(text, 0, 0, "unknown", message_ar("OMNI-NRM-022"), builder.finish())
    share = mirrored / checked
    if mirrored and share >= VISUAL_SHARE:
        builder.apply(RULE_ID, lambda _text: "visual")
        return LineOrientation(
            text, checked, mirrored, "visual", message_ar("OMNI-NRM-020"), builder.finish()
        )
    if mirrored == 0:
        builder.apply(RULE_ID, lambda _text: "logical")
        return LineOrientation(text, checked, 0, "logical", "", builder.finish())
    return LineOrientation(
        text, checked, mirrored, "unknown", message_ar("OMNI-NRM-022"), builder.finish()
    )


@dataclass(frozen=True, slots=True)
class OrientedAmount:
    """An amount, the line it sat on, and what the evidence decided."""

    amount: str
    written: NumberReading
    mirrored: NumberReading | None
    orientation: LineOrientation
    value: Decimal | None
    alternative: Decimal | None
    code: str | None
    reason_ar: str
    rule_id: str = RULE_ID

    @property
    def needs_confirmation(self) -> bool:
        """True when the evidence did not settle the amount."""
        return self.value is None or self.code == "OMNI-NRM-022"

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "amount": self.amount,
            "value": None if self.value is None else str(self.value),
            "alternative": None if self.alternative is None else str(self.alternative),
            "code": self.code,
            "rule_id": self.rule_id,
            "written": self.written.to_dict(),
            "mirrored": None if self.mirrored is None else self.mirrored.to_dict(),
            "orientation": self.orientation.to_dict(),
        }


def _mirror_text(amount: str) -> str:
    """The digits and marks of an amount, reversed; the amount's own words dropped."""
    folded = normalize_digits(amount)
    kept = "".join(char if char in "0123456789.," else " " for char in folded).split()
    longest = max(kept, key=len) if kept else ""
    return longest[::-1]


def orient_amount(
    amount: str,
    *,
    line: str = "",
    lexicon: frozenset[str] | None = None,
    decimal_mark: str = ".",
) -> OrientedAmount:
    """Read an amount under the word evidence of the line it was written on.

    The words decide; the shape of the amount only decides when the line has no
    words to judge. When the two disagree, or neither is there, the amount is
    marked as needing confirmation and both readings are returned.
    """
    written = read_number(amount, decimal_hint=decimal_mark)
    mirror_text = _mirror_text(amount)
    flipped = mirror_text and mirror_text != normalize_digits(amount)
    mirrored = read_number(mirror_text, decimal_hint=decimal_mark) if flipped else None
    orientation = read_orientation(line, lexicon)
    if not has_arabic_indic_digits(amount) or mirrored is None:
        return OrientedAmount(
            amount, written, None, orientation, written.value, None, written.code, written.reason_ar
        )
    places = len(mirror_text) - max(mirror_text.rfind("."), mirror_text.rfind(",")) - 1
    if orientation.verdict == "visual":
        code = "OMNI-NRM-020"
        return OrientedAmount(
            amount,
            written,
            mirrored,
            orientation,
            mirrored.value,
            written.value,
            code,
            message_ar(code),
        )
    if orientation.verdict == "logical":
        return OrientedAmount(
            amount, written, mirrored, orientation, written.value, mirrored.value, None, ""
        )
    # No word evidence: the amount's own shape is the fallback, and only when it
    # settles the question on its own.
    both = written.value is not None and mirrored.value is not None
    if both and places >= IMPOSSIBLE_MONEY_PLACES:
        code = "OMNI-NRM-020"
        return OrientedAmount(
            amount,
            written,
            mirrored,
            orientation,
            mirrored.value,
            written.value,
            code,
            message_ar(code),
        )
    if both:
        code = "OMNI-NRM-022"
        return OrientedAmount(
            amount, written, mirrored, orientation, None, None, code, message_ar(code)
        )
    return OrientedAmount(
        amount, written, mirrored, orientation, written.value, None, written.code, written.reason_ar
    )
