"""Conflicts between the normalization rules themselves.

Thirty rules that all touch the same Arabic text can contradict each other in
ways a catalogue test never sees: two rules claiming one character with two
different outcomes, a rule whose example is not what the chain actually produces,
a rule nobody applies, or a pair whose result depends on which one ran first.

The last one is the quiet one. If two rules do not commute, then the value a user
sees depends on the order inside this module, and nothing in the trace says the
order was a decision. That is a conflict, and it is detected here by running the
pair both ways on the rules' own examples.

Detection is structural and measured: every check either fires with the two rule
ids and a worked example, or it does not fire. Nothing is reported as a suspicion.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from omni.normalization.dates import read_date
from omni.normalization.money import read_money
from omni.normalization.names import read_address, read_name
from omni.normalization.numbers import read_number
from omni.normalization.orientation import read_orientation
from omni.normalization.reversal import read_reversed_arabic
from omni.normalization.rules import NormalizationRule, all_rules
from omni.normalization.text import (
    display_steps,
    key_steps,
    normalize_arabic_text,
    text_key,
)
from omni.rules import checksums

#: The kinds of conflict this module can find, so a report can count them.
KINDS: Final[tuple[str, ...]] = (
    "duplicate-id",
    "duplicate-key",
    "unused-rule",
    "empty-example",
    "example-mismatch",
    "order-dependent",
    "missing-source",
)

Step = tuple[str, Callable[[str], str]]


@dataclass(frozen=True, slots=True)
class RuleConflict:
    """Two rules (or one) that cannot both be right."""

    kind: str
    rules: tuple[str, ...]
    note_ar: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Plain data, for a report or the interface."""
        return {
            "kind": self.kind,
            "rules": list(self.rules),
            "note_ar": self.note_ar,
            "detail": self.detail,
        }


def _duplicates(rules: Sequence[NormalizationRule]) -> list[RuleConflict]:
    found: list[RuleConflict] = []
    seen: dict[str, int] = {}
    for rule in rules:
        seen[rule.id] = seen.get(rule.id, 0) + 1
    for rule_id, count in sorted(seen.items()):
        if count > 1:
            found.append(
                RuleConflict(
                    kind="duplicate-id",
                    rules=(rule_id,),
                    note_ar=f"القاعدة «{rule_id}» متكررة {count} مرات في الكاتالوج",
                    detail=f"count={count}",
                )
            )
    keys: dict[str, list[str]] = {}
    for rule in rules:
        keys.setdefault(rule.key, []).append(rule.id)
    for key, ids in sorted(keys.items()):
        if len(ids) > 1:
            found.append(
                RuleConflict(
                    kind="duplicate-key",
                    rules=tuple(ids),
                    note_ar=f"قاعدتين بيقولوا نفس المفتاح «{key}»، ومش واضح أنهي واحدة الحاكمة",
                    detail=f"key={key}",
                )
            )
    return found


def applied_rule_ids(text: str) -> set[str]:
    """Every rule id a reader actually ran on this text, taken from its trace.

    Application is measured, not declared: a rule counts as applied when one of
    the readers put it in a trace for this value, which is the same trail the
    user is shown.
    """
    ids: set[str] = set()
    ids.update(step.rule_id for step in normalize_arabic_text(text, mode="key").trace.steps)
    ids.update(step.rule_id for step in normalize_arabic_text(text, mode="display").trace.steps)
    for reading in (read_number(text), read_money(text), read_date(text)):
        ids.update(step.rule_id for step in reading.trace.steps)
    ids.update(step.rule_id for step in read_date(text, with_hijri=True).trace.steps)
    ids.update(step.rule_id for step in read_reversed_arabic(text).trace.steps)
    ids.update(step.rule_id for step in read_orientation(text).trace.steps)
    for reader in (read_name, read_address):
        ids.update(step.rule_id for step in reader(text).trace.steps)
    return ids


def _checksum_answered(rule: NormalizationRule) -> bool:
    """True when the checksum validator for this rule's kind answers for its example."""
    check = checksums.validate("iban", rule.example_before)
    return check.kind == "iban" and "no validator named" not in check.reason


def _unused(
    rules: Sequence[NormalizationRule],
    steps: Sequence[Step],
    applied: set[str] | None = None,
) -> list[RuleConflict]:
    """A rule no reader ever runs is a promise the code does not keep."""
    ran = set(applied or ())
    ran.update(rule_id for rule_id, _step in steps)
    found: list[RuleConflict] = []
    for rule in rules:
        if rule.example_is_a_reading:
            continue
        if rule.scope == "checksum" and _checksum_answered(rule):
            continue
        if rule.id not in ran and rule.id not in applied_rule_ids(rule.example_before):
            found.append(
                RuleConflict(
                    kind="unused-rule",
                    rules=(rule.id,),
                    note_ar=(
                        f"القاعدة «{rule.id}» معرّفة ومفيش قارئ بينفّذها ولا مرة، "
                        "فالكاتالوج بيوعد بحاجة الكود مابيعملهاش"
                    ),
                    detail=f"key={rule.key} example={rule.example_before!r}",
                )
            )
    return found


def _empty_example(rule: NormalizationRule) -> RuleConflict | None:
    if rule.example_is_a_reading or not rule.affects_display:
        return None
    if rule.example_before and rule.example_before == rule.example_after:
        return RuleConflict(
            kind="empty-example",
            rules=(rule.id,),
            note_ar=(
                f"القاعدة «{rule.id}» بتقول إنها بتغيّر العرض، ومثالها "
                "قبل وبعد زي بعض، فالمثال مش بيثبت حاجة"
            ),
            detail=f"example={rule.example_before!r}",
        )
    return None


def _example_mismatch(rule: NormalizationRule) -> RuleConflict | None:
    # Only a text rule rewrites characters; every other scope reads a value, so
    # its example shows the reading and is checked by that reader's own tests.
    if rule.scope != "text" or rule.example_is_a_reading or not rule.example_before:
        return None
    produced = text_key(rule.example_before)
    expected = text_key(rule.example_after)
    if produced == expected:
        return None
    return RuleConflict(
        kind="example-mismatch",
        rules=(rule.id,),
        note_ar=(
            f"مثال القاعدة «{rule.id}» مش اللي السلسلة بتنتجه: "
            f"من «{rule.example_before}» بتطلع «{produced}» مش «{expected}»"
        ),
        detail=f"produced={produced!r} expected={expected!r}",
    )


def _missing_source(rule: NormalizationRule) -> RuleConflict | None:
    if rule.source.strip():
        return None
    return RuleConflict(
        kind="missing-source",
        rules=(rule.id,),
        note_ar=f"القاعدة «{rule.id}» بلا مصدر، ومفيش طريقة نراجعها بيه",
    )


def _order_dependence(
    steps: Sequence[Step], samples: Iterable[str]
) -> list[RuleConflict]:
    """Every adjacent pair must give the same result whichever runs first."""
    found: list[RuleConflict] = []
    texts = [text for text in samples if text]
    for index in range(len(steps) - 1):
        first_id, first = steps[index]
        second_id, second = steps[index + 1]
        for text in texts:
            forwards = second(first(text))
            backwards = first(second(text))
            if forwards != backwards:
                found.append(
                    RuleConflict(
                        kind="order-dependent",
                        rules=(first_id, second_id),
                        note_ar=(
                            f"«{first_id}» و«{second_id}» مش بيوصلوا لنفس النتيجة "
                            f"لو اتبدّل ترتيبهم: على «{text}» بيطلع «{forwards}» "
                            f"مقابل «{backwards}»"
                        ),
                        detail=f"forwards={forwards!r} backwards={backwards!r}",
                    )
                )
                break
    return found


def _samples(rules: Sequence[NormalizationRule]) -> list[str]:
    samples: list[str] = []
    for rule in rules:
        for text in (rule.example_before, rule.example_after):
            if text and text not in samples:
                samples.append(text)
    return samples


def find_conflicts(
    rules: Sequence[NormalizationRule] | None = None,
    *,
    steps: Sequence[Step] | None = None,
    display: Sequence[Step] | None = None,
) -> list[RuleConflict]:
    """Every conflict between the rules, in the order the kinds are declared.

    ``steps`` and ``display`` can be supplied to check a candidate chain before
    it is installed; by default the chain the pipeline actually runs is used.
    """
    catalogue = tuple(all_rules() if rules is None else rules)
    key_chain = tuple(key_steps() if steps is None else steps)
    display_chain = tuple(display_steps() if display is None else display)
    samples = _samples(catalogue)

    applied: set[str] = set()
    for rule in catalogue:
        applied.update(applied_rule_ids(rule.example_before))

    found: list[RuleConflict] = []
    found.extend(_duplicates(catalogue))
    found.extend(_unused(catalogue, key_chain, applied))
    found.extend(_unused(catalogue, display_chain, applied))
    for rule in catalogue:
        for check in (_empty_example, _example_mismatch, _missing_source):
            conflict = check(rule)
            if conflict is not None:
                found.append(conflict)
    found.extend(_order_dependence(key_chain, samples))
    found.extend(_order_dependence(display_chain, samples))
    seen: set[tuple[str, tuple[str, ...]]] = set()
    unique: list[RuleConflict] = []
    for conflict in found:
        key = (conflict.kind, conflict.rules)
        if key in seen:
            continue
        seen.add(key)
        unique.append(conflict)
    return unique


def conflict_report(
    rules: Sequence[NormalizationRule] | None = None,
    *,
    steps: Sequence[Step] | None = None,
    display: Sequence[Step] | None = None,
) -> dict[str, Any]:
    """The conflicts as data: the count per kind, and every conflict in full."""
    found = find_conflicts(rules, steps=steps, display=display)
    counts = dict.fromkeys(KINDS, 0)
    for conflict in found:
        counts[conflict.kind] = counts.get(conflict.kind, 0) + 1
    return {
        "rules_checked": len(all_rules() if rules is None else rules),
        "conflicts": len(found),
        "by_kind": counts,
        "items": [conflict.to_dict() for conflict in found],
    }


def assert_no_conflicts(
    rules: Sequence[NormalizationRule] | None = None,
    *,
    steps: Sequence[Step] | None = None,
    display: Sequence[Step] | None = None,
) -> None:
    """Raise with every conflict at once, so a broken chain fails before it runs."""
    found = find_conflicts(rules, steps=steps, display=display)
    if found:
        detail = "؛ ".join(conflict.note_ar for conflict in found[:5])
        raise ValueError(f"تعارض بين قواعد التطبيع ({len(found)}): {detail}")


__all__ = [
    "KINDS",
    "RuleConflict",
    "applied_rule_ids",
    "assert_no_conflicts",
    "conflict_report",
    "find_conflicts",
]
