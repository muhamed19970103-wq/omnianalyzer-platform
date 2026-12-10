"""Arabic-Indic digits that a shaping engine laid out in visual order.

Some PDF generators and some OCR passes emit Arabic-Indic digits in the order
they are drawn rather than the order they are read, so ``٤١٠.٤٠`` arrives as
``٠٤.٠١٤``. Reading that as written gives 4014; reading it backwards gives 410.40.

Reversing a number is a decision that changes money, so this module only takes it
when the shape is the evidence:

* a reversal is only possible when the **written** reading cannot be an amount at
  all, which means three fraction digits or more: an amount in these documents
  carries nought, one or two;
* with a written reading of three or more places, a mirrored reading with exactly
  two is the reversal, and it is reported as one;
* a written reading of nought, one or two places is **never** reversed, however the
  mirror looks: 12.5 stays 12.5, and reading it backwards as 5.21 would be the same
  class of error this module exists to stop;
* when both readings are impossible as amounts there is no evidence, and the value
  is refused instead of guessed.

The extractor applies the same rule inline in ``extract/documents.py``; this is
the version that carries a rule id, a code and an Arabic sentence.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.normalization.numbers import NumberReading, read_number
from omni.normalization.reasons import message_ar
from omni.normalization.trace import NormalizationTrace, TraceBuilder
from omni.rules.normalize import has_arabic_indic_digits, normalize_digits

#: The rule that governs this module, from the catalogue in ``rules.py``.
RULE_ID: Final[str] = "N-NUM-07"
#: The fraction width of money in these documents: two digits.
MONEY_FRACTION: Final[int] = 2
#: Three places or more cannot be an amount, which is what makes a reversal possible.
IMPOSSIBLE_MONEY_FRACTION: Final[int] = 3
#: The digits and marks a reversal may touch. A currency word or a space stops it.
_READABLE: Final[str] = "0123456789.,"


@dataclass(frozen=True, slots=True)
class ReversalReading:
    """What was written, what it reads backwards, and which one is the value."""

    original: str
    written: NumberReading
    mirrored: NumberReading | None
    value: Decimal | None
    code: str | None
    reason_ar: str
    trace: NormalizationTrace
    rule_id: str = RULE_ID

    @property
    def ok(self) -> bool:
        """True when a value came out of the decision."""
        return self.value is not None

    @property
    def reversed(self) -> bool:
        """True when the mirrored reading is the one that was kept."""
        return (
            self.mirrored is not None
            and self.value is not None
            and (
                self.written.value is None
                or self.value == self.mirrored.value != self.written.value
            )
        )

    def explain_ar(self) -> str:
        """The Arabic sentence a person can read beside the value."""
        lines = [f"النص «{self.original}» كما هو مكتوب."]
        if self.written.value is not None:
            lines.append(f"القراءة المباشرة: {self.written.value}.")
        if self.mirrored is not None:
            lines.append(f"القراءة بعد عكس الترتيب: {self.mirrored.value}.")
        if self.reason_ar:
            lines.append(self.reason_ar)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "value": None if self.value is None else str(self.value),
            "reversed": self.reversed,
            "code": self.code,
            "rule_id": self.rule_id,
            "written": self.written.to_dict(),
            "mirrored": None if self.mirrored is None else self.mirrored.to_dict(),
            "trace": self.trace.to_dict(),
        }


def _readable(text: str) -> str:
    """The longest run of digits and marks, with the digits folded.

    A run, not every mark in the text: an Arabic currency token like "ج.م" carries
    a dot of its own, and keeping it would make the mirror of "04.014" into
    ".410.40".
    """
    folded = normalize_digits(text)
    runs = "".join(char if char in _READABLE else " " for char in folded).split()
    with_digits = [run for run in runs if any(char.isdigit() for char in run)]
    return max(with_digits, key=len) if with_digits else ""


def _fraction_digits(cleaned: str) -> int:
    """How many digits sit after the last mark, counted literally.

    Not ``decimal_mark``: whether that mark is a decimal one is exactly the
    question this module is deciding, so the count has to be taken before the
    reading rules answer it. ``04.014`` has three places here even though the
    reader would treat the dot as a thousands mark.
    """
    last = max(cleaned.rfind("."), cleaned.rfind(","))
    if last < 0:
        return 0
    return len(cleaned) - last - 1


def read_reversed_arabic(value: str | None, *, decimal_mark: str = ".") -> ReversalReading:
    """Read a value that may be laid out in visual order, and say which reading won.

    A value with no Arabic-Indic digit is never reversed: a Latin number is not
    laid out by an Arabic shaping pass, and reversing it would be an invention.

    ``decimal_mark`` is the project's own decimal separator, passed to both
    readings. This module already knows the text is reversed and counts the places
    literally, so it has no business letting the reader guess which mark is the
    decimal one: a guessed mark reads ``04.014`` as 4014 and then reverses it into
    a number that never existed. With the mark declared, ``04.014`` reads 4.014 and
    the mirror 410.40, which is what the evidence decides between.
    """
    original = "" if value is None else str(value)
    written = read_number(original, decimal_hint=decimal_mark)
    builder = TraceBuilder(original)
    cleaned = _readable(original)
    if not cleaned or not has_arabic_indic_digits(original):
        return ReversalReading(
            original,
            written,
            None,
            written.value,
            written.code,
            written.reason_ar,
            builder.finish(),
        )

    mirror_text = cleaned[::-1]
    if mirror_text == cleaned:
        return ReversalReading(
            original,
            written,
            None,
            written.value,
            written.code,
            written.reason_ar,
            builder.finish(),
        )

    builder.apply(RULE_ID, lambda _text: mirror_text)
    mirrored = read_number(mirror_text, decimal_hint=decimal_mark)
    written_fraction = _fraction_digits(cleaned)
    mirrored_fraction = _fraction_digits(mirror_text)

    if written_fraction < IMPOSSIBLE_MONEY_FRACTION:
        # The written reading is a money shape, so it is the value: 12.5 is 12.5,
        # never 5.21. The mirror is recorded, not taken.
        return ReversalReading(
            original, written, mirrored, written.value, None, "", builder.finish()
        )
    if mirrored_fraction == MONEY_FRACTION:
        code = "OMNI-NRM-020"
        return ReversalReading(
            original,
            written,
            mirrored,
            mirrored.value,
            code,
            message_ar(code),
            builder.finish(),
        )
    if mirrored_fraction >= IMPOSSIBLE_MONEY_FRACTION:
        code = "OMNI-NRM-021"
        return ReversalReading(
            original, written, mirrored, None, code, message_ar(code), builder.finish()
        )
    return ReversalReading(original, written, mirrored, written.value, None, "", builder.finish())
