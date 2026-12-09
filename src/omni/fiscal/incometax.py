"""Income tax figures that rest on Law 151 of 2026, and nothing else.

Only provisions read from the stored text of the law are here: dividend tax
(Article 56 bis), the real estate disposal tax (Article 43), the presumptive
assessment for small businesses (Article 4 of the law) and the bad-debt
exemption limits (Article 28). Rates and limits come from the pack
``eg-income-2026.json``; no number is written in this file. A date before the
law took effect is refused, because the pack carries no sourced rate for it.

The natural-person brackets and the corporate rate are not here: the stored
text of Law 91 of 2005 is the original, which later laws changed. They stay in
the pack's ``unsourced_items`` until the consolidated text is stored.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.fiscal.money import as_decimal
from omni.fiscal.packs import PackError, RulePack, load_pack
from omni.fiscal.settings import MoneySettings

__all__ = [
    "IncomeTaxError",
    "bad_debt_check",
    "dividend_tax",
    "load_income_pack",
    "presumptive_tax",
    "real_estate_tax",
]

PACK_PATH = Path(__file__).parent / "data" / "eg-income-2026.json"
REVIEW_AR = "تحتاج مراجعة مهني"
ZERO = Decimal("0")


class IncomeTaxError(ValueError):
    """Raised when an income tax figure cannot be produced from sourced rules."""


def load_income_pack(path: str | Path = PACK_PATH) -> RulePack:
    """The validated income pack."""
    return load_pack(path)


def _raw(path: str | Path = PACK_PATH) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return loaded


def _amount(value: Any, field: str) -> Decimal:
    number = as_decimal(value, field=field)
    if number < ZERO:
        raise IncomeTaxError(f"{field} is negative")
    return number


def _result(
    kind: str, tax: Decimal, base: Decimal, rate: Decimal | None, pack: RulePack, **more: Any
) -> dict[str, Any]:
    source_id = more.pop("source_id")
    return {
        "kind": kind,
        "base": str(base),
        "rate": str(rate) if rate is not None else None,
        "tax": str(tax),
        "source_id": source_id,
        "citation": more.pop("citation"),
        "pack": f"{pack.pack_id}@{pack.version}",
        "provisional": False,
        "provisional_label_ar": "",
        "review_note_ar": REVIEW_AR,
        **more,
    }


def dividend_tax(
    amount: Any,
    *,
    day: date,
    listed: bool = False,
    bonus_shares: bool = False,
    settings: MoneySettings | None = None,
    pack: RulePack | None = None,
) -> dict[str, Any]:
    """Tax on a dividend of ``amount`` paid on ``day``, no costs deducted.

    Free (bonus) shares are outside the tax. A day before the law took effect
    raises :class:`PackError`, not a guess.
    """
    loaded = pack or load_income_pack()
    base = _amount(amount, "amount")
    rate_entry = loaded.rate_on("dividend_listed" if listed else "dividend_standard", day)
    cfg = settings or MoneySettings()
    if bonus_shares:
        return _result(
            "dividend",
            ZERO,
            base,
            ZERO,
            loaded,
            source_id=rate_entry.source_id,
            citation=rate_entry.citation,
            exempt_ar="الأسهم المجانية مستثناة",
        )
    tax = cfg.round(base * rate_entry.rate)
    return _result(
        "dividend",
        tax,
        base,
        rate_entry.rate,
        loaded,
        source_id=rate_entry.source_id,
        citation=rate_entry.citation,
        listed=listed,
    )


def real_estate_tax(
    gross_value: Any,
    *,
    day: date,
    settings: MoneySettings | None = None,
    pack: RulePack | None = None,
) -> dict[str, Any]:
    """Tax on the gross disposal value stated in the contract; no deduction."""
    loaded = pack or load_income_pack()
    base = _amount(gross_value, "gross_value")
    rate_entry = loaded.rate_on("real_estate_disposal", day)
    tax = (settings or MoneySettings()).round(base * rate_entry.rate)
    return _result(
        "real_estate",
        tax,
        base,
        rate_entry.rate,
        loaded,
        source_id=rate_entry.source_id,
        citation=rate_entry.citation,
        payment_days=60,
    )


def presumptive_tax(
    turnover: Any,
    *,
    period_start: date,
    period_end: date,
    declared_tax: Any | None = None,
    settings: MoneySettings | None = None,
    pack: RulePack | None = None,
) -> dict[str, Any]:
    """Presumptive assessment for a period in the law's window.

    The result is never below the tax already declared. A turnover of exactly
    1,000,000 falls only under the 0.5% band: the heading of "secondly" says
    "not exceeding one million", but its own top band stops below one million,
    so no band under it covers the edge. The result carries the pack's note on
    that edge. A turnover above 10,000,000 is outside the article.
    """
    loaded = pack or load_income_pack()
    block = _raw()["presumptive"]
    if period_start < date.fromisoformat(
        block["period_start_min"]
    ) or period_end >= date.fromisoformat(block["period_end_before"]):
        raise IncomeTaxError("the period is outside the window the article covers")
    value = _amount(turnover, "turnover")
    cfg = settings or MoneySettings()
    one_million = Decimal(1_000_000)
    if value > Decimal(10_000_000):
        raise IncomeTaxError("turnover above 10,000,000 is not covered by the article")
    at_boundary = value == one_million
    tax: Decimal
    band_id: str
    if value >= one_million:
        band = next(
            b
            for b in block["turnover_bands"]
            if value >= Decimal(b["min"])
            and (
                value < Decimal(b["max_exclusive"])
                if "max_exclusive" in b
                else value <= Decimal(b["max_inclusive"])
            )
        )
        tax = cfg.round(value * Decimal(band["rate"]))
        band_id = band["id"]
        rate: Decimal | None = Decimal(band["rate"])
    else:
        band = next(
            b
            for b in block["fixed_bands"]
            if Decimal(b["min"]) <= value < Decimal(b["max_exclusive"])
        )
        tax = Decimal(band["amount"])
        band_id = band["id"]
        rate = None
    floor_note = None
    if declared_tax is not None:
        declared = _amount(declared_tax, "declared_tax")
        if declared > tax:
            tax = declared
            floor_note = "الناتج هو الضريبة المقرّة لأنها أعلى من الربط"
    return _result(
        "presumptive",
        tax,
        value,
        rate,
        loaded,
        source_id=block["source_id"],
        citation=block["citation"],
        band=band_id,
        floor_note_ar=floor_note,
        boundary_note_ar=block["boundary_note_ar"] if at_boundary else None,
    )


def bad_debt_check(
    debts: list[Any],
    *,
    debtors_balance: Any,
    pack: RulePack | None = None,
) -> dict[str, Any]:
    """Which written-off debts fit the no-proceedings exemption.

    Each debt must be at most the single-debt limit, and the exempt total must
    not exceed the share of the debtors' year-end balance. When the total is
    over the cap, none is declared exempt: the text gives no order to pick by.
    """
    loaded = pack or load_income_pack()
    limit = next(t for t in _raw()["thresholds"] if t["kind"] == "bad_debt_single_egp")
    single = Decimal(limit["value"])
    cap_rate = loaded.rate_on("bad_debt_total_cap", date(2026, 7, 29)).rate
    balance = _amount(debtors_balance, "debtors_balance")
    values = [_amount(d, f"debts[{i}]") for i, d in enumerate(debts)]
    small = [v for v in values if v <= single]
    total_small = sum(small, ZERO)
    cap = balance * cap_rate
    within = total_small <= cap
    return {
        "single_limit": str(single),
        "total_cap": str(cap),
        "candidates_total": str(total_small),
        "exempt_from_proceedings": [str(v) for v in small] if within else [],
        "needs_proceedings": [str(v) for v in values if v > single]
        + ([] if within else [str(v) for v in small]),
        "total_within_cap": within,
        "source_id": limit["source_id"],
        "citation": limit["citation"],
        "pack": f"{loaded.pack_id}@{loaded.version}",
        "review_note_ar": REVIEW_AR,
    }


_ = PackError  # re-exported for callers that catch a missing-rate day
