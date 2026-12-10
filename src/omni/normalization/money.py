"""Money normalization: an exact Decimal, a declared currency, a declared scale.

The three decisions this module refuses to make silently are the three that
cost money: which currency the number is in, how many decimal places that
currency has, and which way a half is rounded. Each one comes from the policy or
from the text, and each one lands in the trace.

A currency whose precision the table does not declare is not rounded at all: the
exact Decimal comes back, ``amount`` stays empty, and the reading carries the
reason. Rounding to a guessed scale is how 1.234 KWD becomes 1.23 KWD.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.normalization.currencies import is_iso_currency, minor_units, name_ar
from omni.normalization.numbers import NumberReading, read_number
from omni.normalization.reasons import message_ar
from omni.normalization.trace import NormalizationTrace, TraceStep
from omni.values.money import Currency, Money, RoundingMode

#: The project default recorded in the plan: half up, one setting per project.
DEFAULT_ROUNDING: Final[RoundingMode] = RoundingMode.HALF_UP
#: A currency with three decimal places (the Gulf dinars) is what turns a bare
#: three-digit tail into a decimal part instead of a thousands group.
THREE_DECIMAL_PLACES: Final[int] = 3


@dataclass(frozen=True, slots=True)
class MoneyPolicy:
    """What the project decided about currencies it is not told about."""

    default_currency: str | None = "EGP"
    rounding: RoundingMode = DEFAULT_ROUNDING

    def to_dict(self) -> dict[str, Any]:
        """Serialise the policy, so a report can state what it assumed."""
        return {
            "default_currency": self.default_currency,
            "rounding": self.rounding.value,
        }


@dataclass(frozen=True, slots=True)
class MoneyReading:
    """An amount as written, the exact value, and the money value when it is one."""

    original: str
    value: Decimal | None
    trace: NormalizationTrace
    amount: Money | None = None
    currency: Currency | None = None
    number: NumberReading | None = None
    code: str | None = None
    reason_ar: str = ""
    note_code: str | None = None
    note_ar: str = ""

    @property
    def ok(self) -> bool:
        """True when a value was read and a currency was established."""
        return self.value is not None and self.code is None

    def explain_ar(self) -> str:
        """The Arabic explanation of the read, the currency and the rounding."""
        lines: list[str] = []
        if not self.ok or self.currency is None:
            lines.append(self.reason_ar)
            return "\n".join(line for line in lines if line)
        lines.append(
            f"قُرئ المبلغ {self.value} {name_ar(self.currency.code)} "
            f"من «{self.original}»."
        )
        if self.amount is not None:
            lines.append(
                f"قُرِّب إلى {self.currency.minor_units} منزلة، وهي منازل العملة المعلنة في ISO 4217."
            )
        if self.note_ar:
            lines.append(self.note_ar)
        detail = self.trace.explain_ar()
        if detail:
            lines.append(detail)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "original": self.original,
            "value": None if self.value is None else str(self.value),
            "currency": None if self.currency is None else self.currency.code,
            "minor_units": None if self.currency is None else self.currency.minor_units,
            "amount": None if self.amount is None else str(self.amount.amount),
            "code": self.code,
            "note_code": self.note_code,
            "trace": self.trace.to_dict(),
        }


def _record_check(trace: NormalizationTrace, rule_id: str) -> NormalizationTrace:
    """Record a rule that ran and confirmed the value without changing it.

    The ISO 4217 check reads the currency code, not the amount, so it changes no
    character of the value: the step says "this rule ran here" and leaves the
    chain and the result exactly as they were.
    """
    return NormalizationTrace(
        original=trace.original,
        result=trace.result,
        steps=(
            *trace.steps,
            TraceStep(rule_id=rule_id, before=trace.result, after=trace.result),
        ),
    )


def _currency_for(code: str) -> Currency | None:
    """Build the currency definition when the table declares its precision."""
    places = minor_units(code)
    if places is None:
        return None
    return Currency(code, places, code, name_ar(code))


def read_money(
    value: str | None,
    *,
    currency: str | None = None,
    policy: MoneyPolicy | None = None,
) -> MoneyReading:
    """Read one written amount, with its currency and its legal scale."""
    settings = policy or MoneyPolicy()
    number = read_number(value)
    code = currency or number.currency or settings.default_currency

    if code is None:
        return MoneyReading(
            original="" if value is None else str(value),
            value=None,
            trace=number.trace,
            number=number,
            code="OMNI-NRM-012",
            reason_ar=message_ar("OMNI-NRM-012"),
        )
    code = code.strip().upper()
    if not is_iso_currency(code):
        return MoneyReading(
            original="" if value is None else str(value),
            value=None,
            trace=_record_check(number.trace, "N-CUR-01"),
            number=number,
            code="OMNI-NRM-011",
            reason_ar=message_ar("OMNI-NRM-011"),
        )
    if not number.ok:
        return MoneyReading(
            original=number.original,
            value=None,
            trace=number.trace,
            number=number,
            code=number.code,
            reason_ar=number.reason_ar,
        )

    note_code = number.note_code
    note_ar = number.note_ar
    places = minor_units(code)
    if number.note_code == "OMNI-NRM-018" and places == THREE_DECIMAL_PLACES:
        # The currency declares three decimal places and the text has exactly
        # three digits after one dot: the dot is the decimal separator here, and
        # the reason is the currency's own precision, not a guess about the file.
        number = read_number(value, decimal_hint=".")
        note_code = None
        note_ar = "قُرئ الفاصل نقطة عشرية لأن العملة نفسها بثلاث منازل معلنة."

    if number.value is None:  # number.ok was checked above, so this cannot happen
        return MoneyReading(
            original=number.original,
            value=None,
            trace=number.trace,
            number=number,
            code=number.code,
            reason_ar=number.reason_ar,
        )
    trace = _record_check(number.trace, "N-CUR-01")
    definition = _currency_for(code)
    if places is None or definition is None:
        return MoneyReading(
            original=number.original,
            value=number.value,
            trace=trace,
            number=number,
            currency=None,
            code=None,
            note_code="OMNI-NRM-017",
            note_ar=message_ar("OMNI-NRM-017"),
        )

    money = Money(number.value, definition)
    rounded = money.quantize(settings.rounding)
    if rounded.amount != number.value:
        trace = NormalizationTrace(
            original=trace.original,
            result=str(rounded.amount),
            steps=(
                *trace.steps,
                TraceStep(
                    rule_id="N-NUM-06",
                    before=str(number.value),
                    after=str(rounded.amount),
                ),
            ),
        )
    return MoneyReading(
        original=number.original,
        value=number.value,
        trace=trace,
        amount=rounded,
        currency=definition,
        number=number,
        note_code=note_code,
        note_ar=note_ar,
    )
