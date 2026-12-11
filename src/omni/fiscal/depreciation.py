"""Tax depreciation and accrual classification from the accounting pack.

Every rate here is read from ``config/packs/accounting-eg-2026.json``; none is
written in code. The pack holds articles 23 to 27 of the Income Tax Law 91 of
2005 as stored in ``docs/sources``. What the text does not settle (a part-year
asset, a base that has already been fully written off) is refused by name, not
filled in. No network is used here.
"""

from __future__ import annotations

from dataclasses import dataclass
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
    "machinery_deduction",
    "next_base",
]

PACK_FILE = "config/packs/accounting-eg-2026.json"
STRAIGHT_LINE = "straight_line_cost"
DECLINING = "declining_base"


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


def machinery_deduction(
    cost: str | Decimal, *, law: str = "half_up", pack: RulePack | None = None
) -> tuple[Decimal, Decimal]:
    """Article 27: the deduction at the start of the period, and the cost left as base."""
    pack = pack or accounting_pack()
    rate = Decimal(str(_entry(pack, "rates", "production_machinery_deduction")["rate"]))
    total = as_decimal(cost, field="machinery cost")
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
