"""A record of every normalization step, chained so a change cannot hide.

The trace answers three questions about any value the platform touched: which
rules ran, which of them changed something, and what the value looked like
before and after each one. The steps are checked for continuity when the trace is
built (each step starts where the previous one ended, and the last one ends at
the result), and each step is hashed together with the hash of the step before
it, so removing or editing a step breaks the chain.

Nothing here decides anything: the trace is evidence, and a value without one
was never normalized by this layer.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from omni.normalization.rules import rule

#: The head of the chain before the first step.
GENESIS: Final[str] = "0" * 64
#: A separator no Arabic text and no number format contains.
SEPARATOR: Final[str] = "\x1f"


def _step_hash(previous: str, rule_id: str, before: str, after: str) -> str:
    payload = SEPARATOR.join((previous, rule_id, before, after))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _short(text: str, limit: int = 40) -> str:
    """Keep a value readable inside an Arabic sentence."""
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else f"{collapsed[:limit]}…"


@dataclass(frozen=True, slots=True)
class TraceStep:
    """One rule, and what it did to the value."""

    rule_id: str
    before: str
    after: str

    @property
    def changed(self) -> bool:
        """True when this rule changed the value."""
        return self.before != self.after

    @property
    def title_ar(self) -> str:
        """The Arabic name of the rule that ran."""
        return rule(self.rule_id).title_ar

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "rule_id": self.rule_id,
            "title_ar": self.title_ar,
            "before": self.before,
            "after": self.after,
            "changed": self.changed,
        }

    def explain_ar(self) -> str:
        """One Arabic line: the rule, why it exists, and what it did here."""
        text = rule(self.rule_id)
        if not self.changed:
            return f"{text.id} — {text.title_ar}: طُبِّقت ولم تغيّر شيئًا."
        return (
            f"{text.id} — {text.title_ar}: {text.why_ar}؛ "
            f"التغيير هنا: «{_short(self.before)}» ← «{_short(self.after)}»."
        )


@dataclass(frozen=True, slots=True)
class NormalizationTrace:
    """The whole path from the original value to the normalized one."""

    original: str
    result: str
    steps: tuple[TraceStep, ...] = ()

    def __post_init__(self) -> None:
        """Refuse a trace that does not join up end to end."""
        cursor = self.original
        for step in self.steps:
            if step.before != cursor:
                raise ValueError(
                    "the trace is discontinuous: a step starts from a value the previous "
                    f"step did not produce ({step.rule_id})"
                )
            cursor = step.after
        if cursor != self.result:
            raise ValueError(
                "the trace ends at a value different from the result: "
                f"{cursor!r} != {self.result!r}"
            )

    @property
    def applied(self) -> tuple[str, ...]:
        """The rules that actually changed the value, in order."""
        return tuple(step.rule_id for step in self.steps if step.changed)

    @property
    def considered(self) -> tuple[str, ...]:
        """Every rule that ran, changed or not."""
        return tuple(step.rule_id for step in self.steps)

    @property
    def changed(self) -> bool:
        """True when any rule changed the value."""
        return bool(self.applied)

    def head(self) -> str:
        """The hash of the last step, or the genesis value for an empty trace."""
        current = GENESIS
        for step in self.steps:
            current = _step_hash(current, step.rule_id, step.before, step.after)
        return current

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report, the ledger and the interface."""
        return {
            "original": self.original,
            "result": self.result,
            "applied": list(self.applied),
            "considered": list(self.considered),
            "head": self.head(),
            "steps": [step.to_dict() for step in self.steps],
        }

    def to_json(self) -> str:
        """The same record as JSON text, with Arabic kept readable."""
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    def explain_ar(self) -> str:
        """The Arabic explanation a user reads beside the value."""
        if not self.steps:
            return "لم تُطبَّق أي قاعدة تطبيع على هذه القيمة."
        if not self.changed:
            return (
                "القيمة سليمة كما هي: "
                f"طُبِّقت {len(self.steps)} قاعدة ولم تغيّر فيها شيئًا."
            )
        lines = [step.explain_ar() for step in self.steps if step.changed]
        return "\n".join(lines)


class TraceBuilder:
    """Collect steps while a pipeline runs, then hand back one checked trace."""

    def __init__(self, original: str) -> None:
        """Start from the value as it was written."""
        self._original = original
        self._cursor = original
        self._steps: list[TraceStep] = []

    @property
    def current(self) -> str:
        """The value as the pipeline has it now."""
        return self._cursor

    def apply(self, rule_id: str, function: Callable[[str], str]) -> str:
        """Run one rule, record the step, and carry the result forward."""
        rule(rule_id)  # an unregistered rule id is a programming error, not a trace
        after = function(self._cursor)
        self._steps.append(TraceStep(rule_id=rule_id, before=self._cursor, after=after))
        self._cursor = after
        return after

    def note(self, rule_id: str) -> None:
        """Record that a rule ran without changing the value."""
        rule(rule_id)
        self._steps.append(TraceStep(rule_id=rule_id, before=self._cursor, after=self._cursor))

    def finish(self) -> NormalizationTrace:
        """Close the trace, which checks that every step joins the next."""
        return NormalizationTrace(
            original=self._original, result=self._cursor, steps=tuple(self._steps)
        )


def verify_record(record: dict[str, Any]) -> bool:
    """Recompute the chain of a serialised trace and compare it with its head.

    A record whose steps were edited, reordered, dropped or added no longer
    hashes to the head it was saved with, so a report can prove that the trail
    it shows is the trail that was written.
    """
    current = GENESIS
    for step in record.get("steps") or []:
        current = _step_hash(
            current,
            str(step.get("rule_id", "")),
            str(step.get("before", "")),
            str(step.get("after", "")),
        )
    return current == record.get("head")


def static_trace(original: str, result: str, rule_ids: tuple[str, ...]) -> NormalizationTrace:
    """Build a trace for a decision made in one step by a named set of rules.

    Used where a rule does not transform text character by character, such as
    "the currency is in ISO 4217": the value is unchanged and the rules are
    recorded as considered, so the decision still carries a reason and a source.
    """
    steps = tuple(TraceStep(rule_id=rule_id, before=result, after=result) for rule_id in rule_ids)
    if steps:
        first = TraceStep(rule_id=steps[0].rule_id, before=original, after=result)
        steps = (first, *steps[1:])
    return NormalizationTrace(original=original, result=result, steps=steps)
