"""The comparisons that produce a match, each one carrying its own reason.

One rule, one question, one number: are the two tax numbers equal, how much of the
two names' vocabulary is shared, do the two amounts agree to the piastre. The
engine weighs the answers; this module only asks them and writes the answer down
as :class:`Evidence`, quoting both values exactly as the sources printed them and
both keys as they were derived.

Two rules are guards rather than weights. A hard identifier that matches proves
identity, and a hard identifier that differs proves two entities; neither needs a
score, so both carry a weight of zero and the engine reads them first.

:data:`RULE_LABELS_AR` gives every rule the sentence the interface shows, so the
screen never has to invent one from a rule id.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from omni.analysis.cross_source.amounts import amounts_agree
from omni.analysis.cross_source.keys import (
    address_score,
    name_key,
    sequence_score,
    token_set_score,
)
from omni.analysis.cross_source.records import (
    HARD_IDENTIFIER_KINDS,
    EntityRecord,
    Identifier,
    IdentifierKind,
)

#: The sentence the interface shows for each rule.
RULE_LABELS_AR: Final[dict[str, str]] = {
    "identifier.tax_id.equal": "الرقم الضريبي متطابق",
    "identifier.tax_id.conflict": "الرقم الضريبي مختلف — كيانان مختلفان",
    "identifier.tax_id.differs": "الرقم الضريبي مختلف — سجلان مختلفان",
    "identifier.national_id.equal": "الرقم القومي متطابق",
    "identifier.national_id.conflict": "الرقم القومي مختلف — كيانان مختلفان",
    "identifier.national_id.differs": "الرقم القومي مختلف — سجلان مختلفان",
    "identifier.commercial_registry.equal": "السجل التجاري متطابق",
    "identifier.commercial_registry.conflict": "السجل التجاري مختلف — كيانان مختلفان",
    "identifier.commercial_registry.differs": "السجل التجاري مختلف — سجلان مختلفان",
    "identifier.iban.equal": "رقم الآيبان متطابق",
    "identifier.iban.conflict": "رقم الآيبان مختلف — كيانان مختلفان",
    "identifier.iban.differs": "رقم الآيبان مختلف — سجلان مختلفان",
    "identifier.account_no.equal": "رقم الحساب متطابق",
    "identifier.account_no.conflict": "رقم الحساب مختلف",
    "identifier.customer_no.equal": "كود العميل متطابق",
    "identifier.customer_no.conflict": "كود العميل مختلف",
    "identifier.contradiction": "رقم متطابق ورقم آخر مختلف — البيانات متناقضة",
    "name.token_set": "كلمات الاسم متقاربة",
    "name.sequence": "حروف الاسم متقاربة",
    "name.absent": "الاسم لا يحمل كلمات تميّز",
    "address.token_set": "كلمات العنوان متقاربة",
    "phone.equal": "الهاتف متطابق",
    "phone.differs": "الهاتف مختلف",
    "email.equal": "البريد الإلكتروني متطابق",
    "email.differs": "البريد الإلكتروني مختلف",
    "amount.equal": "المبلغ متطابق",
    "amount.differs": "المبلغ مختلف",
    "amount.currency_conflict": "عملة المبلغ مختلفة",
    "none.comparable": "لا يوجد حقل قابل للمقارنة",
}

#: A name needs at least this many identity tokens to be compared by vocabulary.
_NO_TOKENS: Final[float] = 0.0


@dataclass(frozen=True, slots=True)
class Evidence:
    """One comparison, quoted both ways, with the weight it carried.

    ``weight`` is zero for a guard (a hard identifier, or a comparison that could
    not score) and positive for a field the score is an average of.
    """

    rule: str
    field: str
    left: str
    right: str
    left_key: str
    right_key: str
    score: float
    weight: float = 0.0
    hard: bool = False
    note: str = ""

    @property
    def contribution(self) -> float:
        """How much this comparison adds to the weighted score."""
        return self.score * self.weight

    @property
    def label_ar(self) -> str:
        """The sentence the interface shows for this comparison."""
        return RULE_LABELS_AR.get(self.rule, self.rule)

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view that keeps both original values."""
        return {
            "rule": self.rule,
            "field": self.field,
            "left": self.left,
            "right": self.right,
            "left_key": self.left_key,
            "right_key": self.right_key,
            "score": round(self.score, 6),
            "weight": round(self.weight, 6),
            "contribution": round(self.contribution, 6),
            "hard": self.hard,
            "note": self.note,
            "label_ar": self.label_ar,
        }


def _identifier_values(record: EntityRecord, kind: IdentifierKind) -> tuple[Identifier, ...]:
    """Every identifier of ``kind`` the record carries, in the order it was written."""
    return tuple(item for item in record.identifiers if item.kind is kind)


def _identifier_evidence(
    left: EntityRecord, right: EntityRecord, kind: IdentifierKind, weight: float
) -> Evidence | None:
    """Compare one identifier kind, on the whole set of values each side carries.

    A record may print more than one value of a kind: a group re-registers, a branch
    keeps its own commercial registration, and one export prints the old tax number
    beside the new one. Reading only the first value turns a shared number into a
    disagreement, so the comparison reads the set: any shared value makes the two
    sides agree, and only a kind whose values do not overlap at all disagrees.
    """
    first = _identifier_values(left, kind)
    second = _identifier_values(right, kind)
    if not first or not second:
        return None
    left_keys = tuple(dict.fromkeys(item.key for item in first))
    right_keys = tuple(dict.fromkeys(item.key for item in second))
    shared = tuple(key for key in left_keys if key in set(right_keys))
    equal = bool(shared)
    suffix = "equal" if equal else "conflict"
    hard = kind in HARD_IDENTIFIER_KINDS
    if hard and equal:
        note = (
            f"{kind.value} is issued once per legal entity, and the two sides share "
            f"{len(shared)} of their values"
        )
    elif hard:
        note = f"{kind.value} is issued once per legal entity"
    else:
        note = f"{kind.value} is minted by the system that printed it, so it corroborates"
    return Evidence(
        rule=f"identifier.{kind.value}.{suffix}",
        field=kind.value,
        left=", ".join(item.raw for item in first),
        right=", ".join(item.raw for item in second),
        left_key=", ".join(left_keys),
        right_key=", ".join(right_keys),
        score=1.0 if equal else 0.0,
        weight=0.0 if hard else weight,
        hard=hard,
        note=note,
    )


def _name_evidence(left: EntityRecord, right: EntityRecord, weight: float) -> Evidence | None:
    """Compare the names, taking the strongest of vocabulary and character score."""
    left_names, right_names = left.names, right.names
    if not left_names or not right_names:
        return None
    best: Evidence | None = None
    for left_name in left_names:
        for right_name in right_names:
            tokens = token_set_score(left_name, right_name)
            sequence = sequence_score(left_name, right_name)
            if tokens == _NO_TOKENS and sequence == _NO_TOKENS:
                continue
            rule = "name.token_set" if tokens >= sequence else "name.sequence"
            score = max(tokens, sequence)
            candidate = Evidence(
                rule=rule,
                field="name",
                left=left_name,
                right=right_name,
                left_key=name_key(left_name),
                right_key=name_key(right_name),
                score=score,
                weight=weight,
                note=f"token set {tokens:.3f}, character similarity {sequence:.3f}",
            )
            if best is None or candidate.score > best.score:
                best = candidate
    if best is not None:
        return best
    return Evidence(
        rule="name.absent",
        field="name",
        left=left.name,
        right=right.name,
        left_key="",
        right_key="",
        score=0.0,
        weight=0.0,
        note="both names are made only of legal-form words, so they carry no identity",
    )


def _address_evidence(left: EntityRecord, right: EntityRecord, weight: float) -> Evidence | None:
    """Compare the addresses by vocabulary."""
    if not left.address.strip() or not right.address.strip():
        return None
    score = address_score(left.address, right.address)
    return Evidence(
        rule="address.token_set",
        field="address",
        left=left.address,
        right=right.address,
        left_key=" ".join(left.address_key),
        right_key=" ".join(right.address_key),
        score=score,
        weight=weight,
        note="shared address words over all address words",
    )


def _phone_evidence(left: EntityRecord, right: EntityRecord, weight: float) -> Evidence | None:
    """Compare the phone numbers on their subscriber digits."""
    if not left.phone_key or not right.phone_key:
        return None
    equal = left.phone_key == right.phone_key
    return Evidence(
        rule="phone.equal" if equal else "phone.differs",
        field="phone",
        left=left.phone,
        right=right.phone,
        left_key=left.phone_key,
        right_key=right.phone_key,
        score=1.0 if equal else 0.0,
        weight=weight,
        note="compared on the subscriber digits, so a country code does not split them",
    )


def _email_evidence(left: EntityRecord, right: EntityRecord, weight: float) -> Evidence | None:
    """Compare the email addresses, folded."""
    if not left.email_key or not right.email_key:
        return None
    equal = left.email_key == right.email_key
    return Evidence(
        rule="email.equal" if equal else "email.differs",
        field="email",
        left=left.email,
        right=right.email,
        left_key=left.email_key,
        right_key=right.email_key,
        score=1.0 if equal else 0.0,
        weight=weight,
        note="folded to lower case with no spaces",
    )


def _amount_evidence(
    left: EntityRecord, right: EntityRecord, weight: float, tolerance: Decimal
) -> Evidence | None:
    """Compare the amounts exactly, within the policy's tolerance."""
    if left.amount is None or right.amount is None:
        return None
    if left.currency and right.currency and left.currency != right.currency:
        return Evidence(
            rule="amount.currency_conflict",
            field="amount",
            left=f"{left.amount} {left.currency}",
            right=f"{right.amount} {right.currency}",
            left_key=left.currency,
            right_key=right.currency,
            score=0.0,
            weight=weight,
            note="the two amounts are in different currencies and were not compared",
        )
    agree = amounts_agree(left.amount, right.amount, tolerance)
    return Evidence(
        rule="amount.equal" if agree else "amount.differs",
        field="amount",
        left=format(left.amount, "f"),
        right=format(right.amount, "f"),
        left_key=format(left.amount.normalize(), "f"),
        right_key=format(right.amount.normalize(), "f"),
        score=1.0 if agree else 0.0,
        weight=weight,
        note=f"agreement within a tolerance of {tolerance}",
    )


def compare_records(
    left: EntityRecord,
    right: EntityRecord,
    *,
    weights: Mapping[str, float],
    amount_tolerance: Decimal = Decimal("0.01"),
) -> tuple[Evidence, ...]:
    """Every comparison the two records allow, in a stable order.

    A field only one side carries produces no evidence at all: an empty cell is not
    agreement, and counting it as one is how a thin record turns into a confident
    wrong answer.
    """
    evidence: list[Evidence] = []
    for kind in IdentifierKind:
        found = _identifier_evidence(left, right, kind, weights.get(kind.value, 0.0))
        if found is not None:
            evidence.append(found)
    builders = (
        ("name", _name_evidence),
        ("address", _address_evidence),
        ("phone", _phone_evidence),
        ("email", _email_evidence),
    )
    for field_name, builder in builders:
        found_soft = builder(left, right, weights.get(field_name, 0.0))
        if found_soft is not None:
            evidence.append(found_soft)
    amount = _amount_evidence(left, right, weights.get("amount", 0.0), amount_tolerance)
    if amount is not None:
        evidence.append(amount)
    return tuple(evidence)
