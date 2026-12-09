"""The rule expression evaluator.

The language is closed: a node is an operator with arguments, a field reference,
or a constant. There is no ``eval`` and no attribute access, so a rule pack can
never reach outside its own data. Money arithmetic is ``Decimal``; mixing two
currencies without an FX table is an error, not a silent conversion.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from omni.core.exceptions import OmniError
from omni.rules.models import Expression, FieldSpec, Jurisdiction


class EvaluationError(OmniError):
    """Raised when an expression cannot be evaluated."""

    def __init__(
        self, message: str, *, code: str = "OMNI-RULES-010", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a code from the rules range."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class FxRate:
    """One exchange rate, with the day it is valid for."""

    base: str
    quote: str
    rate: Decimal
    as_of: date


@dataclass(frozen=True, slots=True)
class FxTable:
    """A dated table of rates; a stale or missing rate is an error."""

    rates: tuple[FxRate, ...]
    max_age_days: int = 3

    def rate(self, base: str, quote: str, on_date: date) -> Decimal:
        """Return the rate for ``base``→``quote`` on ``on_date``."""
        if base == quote:
            return Decimal("1")
        for rate in self.rates:
            if rate.base == base and rate.quote == quote:
                age = (on_date - rate.as_of).days
                if age > self.max_age_days:
                    raise EvaluationError(
                        "the exchange rate is older than the table allows",
                        code="OMNI-RULES-013",
                        context={
                            "base": base,
                            "quote": quote,
                            "as_of": rate.as_of.isoformat(),
                            "age_days": age,
                            "max_age_days": self.max_age_days,
                        },
                    )
                return rate.rate
        raise EvaluationError(
            "no exchange rate for this currency pair",
            code="OMNI-RULES-014",
            context={"base": base, "quote": quote, "on_date": on_date.isoformat()},
        )


@dataclass(frozen=True, slots=True)
class EvaluationContext:
    """Everything an expression is allowed to read."""

    record: Mapping[str, Any]
    on_date: date
    jurisdiction: Jurisdiction
    fx: FxTable | None = None
    specs: Mapping[str, FieldSpec] = field(default_factory=dict)

    def value(self, name: str) -> Any:
        """Return a coerced field value, or raise when it is missing."""
        if name not in self.record:
            raise EvaluationError(
                "the record has no value for a field the rule reads",
                code="OMNI-RULES-011",
                context={"field": name},
            )
        raw = self.record[name]
        spec = self.specs.get(name)
        if raw is None:
            return None
        if spec is None:
            return raw
        return coerce(raw, spec)


def coerce(raw: Any, spec: FieldSpec) -> Any:
    """Convert a raw value to the type the field declares."""
    if raw is None:
        return None
    try:
        if spec.dtype in {"money", "decimal", "quantity"}:
            if isinstance(raw, Decimal):
                return raw
            if isinstance(raw, bool):
                raise ValueError("boolean is not a number")
            return Decimal(str(raw).strip())
        if spec.dtype == "integer":
            if isinstance(raw, bool):
                raise ValueError("boolean is not an integer")
            return int(str(raw).strip())
        if spec.dtype == "date":
            return to_date(raw)
        if spec.dtype == "boolean":
            if isinstance(raw, bool):
                return raw
            text = str(raw).strip().lower()
            if text in {"true", "1", "yes", "نعم"}:
                return True
            if text in {"false", "0", "no", "لا"}:
                return False
            raise ValueError("not a boolean")
        return str(raw)
    except (InvalidOperation, ValueError) as exc:
        raise EvaluationError(
            "a field value is not the type the rule declares",
            code="OMNI-RULES-012",
            context={"field": spec.name, "dtype": spec.dtype, "value": str(raw)[:60]},
        ) from exc


def to_date(value: Any) -> date:
    """Parse a date from an ISO string, a ``date`` or a ``datetime``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise EvaluationError(
            "a date field is not in ISO form",
            code="OMNI-RULES-015",
            context={"value": text[:40]},
        ) from exc


def _number(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or value is None:
        raise EvaluationError(
            "an arithmetic operand is not a number",
            code="OMNI-RULES-016",
            context={"value": str(value)[:40]},
        )
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise EvaluationError(
            "an arithmetic operand is not a number",
            code="OMNI-RULES-016",
            context={"value": str(value)[:40]},
        ) from exc


def _looks_numeric(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        Decimal(value.strip())
    except InvalidOperation:
        return False
    return True


def _compare(left: Any, right: Any, op: str) -> bool:
    if isinstance(left, Decimal) or isinstance(right, Decimal):
        left, right = _number(left), _number(right)
    elif isinstance(left, date) or isinstance(right, date):
        left, right = to_date(left), to_date(right)
    elif _looks_numeric(left) and _looks_numeric(right):
        # Two numeric strings compare as numbers, so "5" is not above "10".
        left, right = _number(left), _number(right)
    if op == "eq":
        return bool(left == right)
    if op == "ne":
        return bool(left != right)
    if op == "lt":
        return bool(left < right)
    if op == "le":
        return bool(left <= right)
    if op == "gt":
        return bool(left > right)
    return bool(left >= right)


def evaluate(expression: Expression, context: EvaluationContext) -> Any:
    """Evaluate one expression node and return its value."""
    if expression.ref is not None:
        return context.value(expression.ref)
    if expression.const is not None:
        return expression.const
    op = expression.op
    args = expression.args
    if op == "and":
        return all(bool(evaluate(arg, context)) for arg in args)
    if op == "or":
        return any(bool(evaluate(arg, context)) for arg in args)
    if op == "not":
        return not bool(evaluate(args[0], context))
    if op in {"eq", "ne", "lt", "le", "gt", "ge"}:
        if len(args) != 2:
            raise EvaluationError(
                f"operator {op!r} takes exactly two arguments",
                code="OMNI-RULES-017",
                context={"op": op, "count": len(args)},
            )
        return _compare(evaluate(args[0], context), evaluate(args[1], context), op)
    if op in {"add", "sub", "mul", "div"}:
        values = [_number(evaluate(arg, context)) for arg in args]
        total = values[0]
        for value in values[1:]:
            if op == "add":
                total += value
            elif op == "sub":
                total -= value
            elif op == "mul":
                total *= value
            else:
                if value == 0:
                    raise EvaluationError(
                        "division by zero in a rule expression",
                        code="OMNI-RULES-018",
                        context={"op": op},
                    )
                total /= value
        return total
    if op == "abs":
        return abs(_number(evaluate(args[0], context)))
    if op == "neg":
        return -_number(evaluate(args[0], context))
    if op == "round":
        if len(args) != 2:
            raise EvaluationError(
                "round takes a value and a number of digits",
                code="OMNI-RULES-017",
                context={"op": op, "count": len(args)},
            )
        digits = int(_number(evaluate(args[1], context)))
        return round(_number(evaluate(args[0], context)), digits)
    if op == "coalesce":
        for arg in args:
            value = evaluate(arg, context)
            if value is not None:
                return value
        return None
    if op == "in":
        value = evaluate(args[0], context)
        options = [evaluate(arg, context) for arg in args[1:]]
        return any(_compare(value, option, "eq") for option in options)
    if op == "between":
        if len(args) != 3:
            raise EvaluationError(
                "between takes a value, a lower and an upper bound",
                code="OMNI-RULES-017",
                context={"op": op, "count": len(args)},
            )
        value, low, high = (evaluate(arg, context) for arg in args)
        return _compare(value, low, "ge") and _compare(value, high, "le")
    if op == "is_null":
        return evaluate(args[0], context) is None
    if op == "len":
        value = evaluate(args[0], context)
        if value is None:
            raise EvaluationError("len of a null value", code="OMNI-RULES-019", context={"op": op})
        return len(str(value))
    if op == "lower":
        return str(evaluate(args[0], context)).lower()
    if op == "upper":
        return str(evaluate(args[0], context)).upper()
    if op in {"startswith", "endswith", "contains"}:
        if len(args) != 2:
            raise EvaluationError(
                f"operator {op!r} takes exactly two arguments",
                code="OMNI-RULES-017",
                context={"op": op, "count": len(args)},
            )
        haystack = str(evaluate(args[0], context))
        needle = str(evaluate(args[1], context))
        if op == "startswith":
            return haystack.startswith(needle)
        if op == "endswith":
            return haystack.endswith(needle)
        return needle in haystack
    if op == "date_between":
        if len(args) != 3:
            raise EvaluationError(
                "date_between takes a value, a start and an end",
                code="OMNI-RULES-017",
                context={"op": op, "count": len(args)},
            )
        day = to_date(evaluate(args[0], context))
        start = to_date(evaluate(args[1], context))
        end = to_date(evaluate(args[2], context))
        return start <= day <= end
    raise EvaluationError(
        "unknown operator reached the evaluator",
        code="OMNI-RULES-017",
        context={"op": op},
    )
