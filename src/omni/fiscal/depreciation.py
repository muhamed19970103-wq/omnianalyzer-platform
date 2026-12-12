"""Tax depreciation and accrual classification from the accounting pack.

Every rate here is read from ``config/packs/accounting-eg-2026.json``; none is
written in code. The pack holds articles 23 to 27 of the Income Tax Law 91 of
2005 as stored in ``docs/sources``. What the text does not settle (a base that
has already been fully written off) is refused by name, not filled in. No
network is used here.

A part-period asset is settled, and the settlement is not an estimate: the
Executive Regulations of the same law (MoF decree 991 of 2005), article 34 item
1 paragraph (c), computes the period's depreciation on each group's balance
**without regard to the period its assets were used**, carrying the remaining
balance into the next tax period as the base. The rule is stored in the pack as
``part_period`` with its own source, and a pack that carries no such rule is
refused by name: a missing rule is not a licence to apportion by months.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.core.frozen import resource_root
from omni.fiscal.money import MoneyError, as_decimal, round_by_law
from omni.fiscal.packs import RulePack, load_pack

__all__ = [
    "AccountingPackError",
    "Depreciation",
    "accounting_pack",
    "classify_accrual",
    "depreciate",
    "depreciate_group",
    "machinery_deduction",
    "next_base",
    "part_period_rule",
]

PACK_FILE = "config/packs/accounting-eg-2026.json"
STRAIGHT_LINE = "straight_line_cost"
DECLINING = "declining_base"
#: The only part-period rule this module can compute from a stored source.
NO_APPORTIONMENT = "none"


class AccountingPackError(ValueError):
    """Raised when the pack cannot answer, and the answer is not guessed."""


@dataclass(frozen=True)
class Depreciation:
    """One period's depreciation, with the pack rule it came from."""

    kind: str
    method: str
    base: Decimal
    rate: Decimal
    amount: Decimal
    fully_deducted: bool
    source_id: str
    verified: bool

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "kind": self.kind,
            "method": self.method,
            "base": str(self.base),
            "rate": str(self.rate),
            "amount": str(self.amount),
            "fully_deducted": self.fully_deducted,
            "source_id": self.source_id,
            "verified": self.verified,
        }


def accounting_pack(root: str | Path | None = None) -> RulePack:
    """Load the accounting pack from the repository root."""
    base = Path(root) if root is not None else resource_root()
    return load_pack(base / PACK_FILE)


def _entry(pack: RulePack, section: str, kind: str) -> dict[str, Any]:
    for entry in pack.raw.get(section) or ():
        if entry.get("kind") == kind:
            return dict(entry)
    known = sorted(str(e.get("kind")) for e in pack.raw.get(section) or ())
    raise AccountingPackError(f"{kind!r} is not a {section} kind of pack {pack.pack_id}: {known}")


def depreciate(
    kind: str,
    amount: str | Decimal,
    *,
    law: str = "half_up",
    pack: RulePack | None = None,
) -> Depreciation:
    """Depreciation for one full tax period.

    ``amount`` is the cost for a straight-line kind and the opening depreciable
    base for a declining-base kind. A land, art, monument or jewelry kind is
    refused: article 25 item 4 says no depreciation is calculated for them. A
    part period is not offered, because the stored text gives no rule for it.
    """
    pack = pack or accounting_pack()
    for item in pack.raw.get("non_depreciable") or ():
        if item["kind"] == kind:
            raise AccountingPackError(
                f"{kind!r} ({item['item_ar']}) is not depreciable: article 25 item 4"
            )
    entry = _entry(pack, "rates", kind)
    method = str(entry["method"])
    if method not in (STRAIGHT_LINE, DECLINING):
        raise AccountingPackError(
            f"{kind!r} is a {method} item, not a depreciation rate; use its own rule"
        )
    try:
        base = as_decimal(amount, field="depreciation amount")
    except MoneyError as exc:
        raise AccountingPackError(str(exc)) from exc
    if base < 0:
        raise AccountingPackError(
            "a negative base is not depreciated; article 26 adds it to profit"
        )
    rate = Decimal(str(entry["rate"]))
    limit = Decimal(
        str(_entry(pack, "thresholds", "depreciation_small_base_writeoff_egp")["value"])
    )
    if method == DECLINING and base <= limit:
        # Article 26: a base at or under the limit is a deductible cost in full.
        return Depreciation(
            kind, method, base, rate, round_by_law(base, law), True,
            str(entry["source_id"]), bool(entry.get("verified")),
        )  # fmt: skip
    return Depreciation(
        kind, method, base, rate, round_by_law(base * rate, law), False,
        str(entry["source_id"]), bool(entry.get("verified")),
    )  # fmt: skip


def part_period_rule(
    pack: RulePack | None = None, *, on_date: date | None = None
) -> dict[str, Any]:
    """The pack's stored rule for an asset held part of a tax period.

    ACC-01. The rule is article 34 item 1 paragraph (c) of the Executive
    Regulations 991 of 2005: the period's depreciation is computed on each
    group's balance without regard to the period its assets were used. A pack
    that carries no rule, or a rule of a kind this module cannot compute from a
    stored source, is refused by name. Absence is not permission.
    """
    pack = pack or accounting_pack()
    entries = [dict(entry) for entry in pack.raw.get("part_period") or ()]
    if not entries:
        raise AccountingPackError(
            f"pack {pack.pack_id} stores no part_period rule, so a part-period asset is "
            "refused rather than apportioned by months"
        )
    day = on_date or date.today()  # noqa: DTZ011 - a tax date, not a timestamp
    for entry in entries:
        start = date.fromisoformat(str(entry["from"]))
        end = date.fromisoformat(str(entry["to"])) if entry.get("to") else None
        if start <= day and (end is None or day <= end):
            source_id = str(entry.get("source_id") or "")
            if source_id not in pack.sources:
                raise AccountingPackError(
                    f"pack {pack.pack_id} part_period cites source {source_id!r}, "
                    "which the pack does not carry"
                )
            return entry
    raise AccountingPackError(
        f"pack {pack.pack_id} has no part_period rule in force on {day.isoformat()}"
    )


def depreciate_group(
    kind: str,
    *,
    opening: str | Decimal = "0",
    additions: str | Decimal = "0",
    proceeds: str | Decimal = "0",
    on_date: date | None = None,
    law: str = "half_up",
    pack: RulePack | None = None,
) -> Depreciation:
    """Depreciation of one asset group for a tax period, from article 34 item 1.

    **Which paragraph this is:** the no-apportionment rule is article 25 item (3),
    the machinery and equipment paragraph (50% / 25%), and the rate itself is
    looked up in the pack by ``kind`` — a buildings kind takes article 25 item
    (1)'s 5%, not item (3)'s rates. Nothing maps one kind onto another, and a
    kind the pack does not name is refused rather than given a neighbour's rate.

    The base is the group's opening balance plus the period's additions less the
    period's disposals, and the rate is the full period's rate: article 34 item 1
    paragraph (c) computes it **without regard to the period the assets were
    used**. A purchase in November therefore takes the same rate as a purchase in
    January. There is no ``months`` argument on purpose: apportioning by time has
    no stored source, so it cannot be asked for here and quietly answered.
    """
    pack = pack or accounting_pack()
    rule = part_period_rule(pack, on_date=on_date)
    if str(rule.get("kind")) != NO_APPORTIONMENT:
        raise AccountingPackError(
            f"part_period kind {rule.get('kind')!r} is not computable from the stored text; "
            f"only {NO_APPORTIONMENT!r} is"
        )
    try:
        base = (
            as_decimal(opening, field="group opening balance")
            + as_decimal(additions, field="group additions")
            - as_decimal(proceeds, field="group disposals")
        )
    except MoneyError as exc:
        raise AccountingPackError(str(exc)) from exc
    if base < 0:
        raise AccountingPackError(
            "the group's balance is negative; article 26 adds it to the period's profit "
            "instead of depreciating it"
        )
    return depreciate(kind, base, law=law, pack=pack)


def machinery_deduction(
    cost: str | Decimal,
    *,
    requested: bool = False,
    law: str = "half_up",
    pack: RulePack | None = None,
) -> tuple[Decimal, Decimal]:
    """Article 27 as amended: the deduction only when the taxpayer asked for it.

    Law 17 of 2015 replaced article 27 from 13 March 2015: the 30% is deducted
    «يجوز بناء على طلب الممول», and where no request is made «تطبق نسب الإهلاك
    الواردة بالمادتين (٢٥، ٢٦)». The default is therefore ``requested=False``:
    the program does not assume a taxpayer asked for anything, and a caller that
    knows a request was filed says so.

    Returns the deduction and the cost left as the depreciation base. With no
    request the deduction is zero and the whole cost stays the base, which is
    what articles 25 and 26 then charge on.
    """
    pack = pack or accounting_pack()
    entry = _entry(pack, "rates", "production_machinery_deduction")
    total = as_decimal(cost, field="machinery cost")
    if not requested:
        return Decimal("0.00"), total
    rate = Decimal(str(entry["rate"]))
    deduction = round_by_law(total * rate, law)
    return deduction, total - deduction


def next_base(
    opening: str | Decimal,
    *,
    additions: str | Decimal = "0",
    depreciation: str | Decimal = "0",
    proceeds: str | Decimal = "0",
) -> tuple[Decimal, Decimal]:
    """Article 26: the closing base, and the amount added to profit when it is negative."""
    closing = (
        as_decimal(opening, field="opening")
        + as_decimal(additions, field="additions")
        - as_decimal(depreciation, field="depreciation")
        - as_decimal(proceeds, field="proceeds")
    )
    if closing < 0:
        return Decimal(0), -closing
    return closing, Decimal(0)


def classify_accrual(is_provision: bool, *, pack: RulePack | None = None) -> dict[str, Any]:
    """Split a provision or reserve from an accrued expense.

    A provision or reserve is not deductible (article 24 item 1) and is refused
    as a deduction. An accrued expense is not decided by the pack: article 23
    lists the deductible costs, and whether an item falls inside the list is the
    reviewer's decision, so the answer says so instead of deducting.
    """
    pack = pack or accounting_pack()
    rules = {rule["rule_id"]: rule for rule in pack.rules}
    if is_provision:
        rule = rules["eg-accounting-art24-reserves"]
        return {"deductible": False, "decision": "refused", "rule_id": rule["rule_id"],
                "citation": rule["citation"], "source_id": rule["source_id"]}  # fmt: skip
    rule = rules["eg-accounting-art23-enumerated"]
    return {"deductible": None, "decision": "needs_reviewer", "rule_id": rule["rule_id"],
            "citation": rule["citation"], "source_id": rule["source_id"]}  # fmt: skip
