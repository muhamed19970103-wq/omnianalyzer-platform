"""Natural-person brackets and the general corporate rate.

Article 8 of the Income Tax Law 91 of 2005, as substituted by Law 7 of 2024, is
read from the stored Official Gazette text: six rates, and above 600,000 pounds
the lowest band drops away so the next rate starts from the first pound. The
schedule therefore changes at 600,000, 700,000, 800,000, 900,000 and 1,200,000,
and a pound over a step can cost far more than a pound.

The general corporate rate rests on a stored secondary page, not on an official
text, so it is marked provisional. Every result carries ``provisional`` and
``provisional_label_ar`` so a screen or a report can show the mark, and a caller
that must not show an unverified number passes ``require_final=True`` and gets a
refusal instead of a figure. No network is used here.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any

from omni.fiscal.money import as_decimal
from omni.fiscal.packs import RulePack, load_pack
from omni.fiscal.settings import MoneySettings

__all__ = [
    "PROVISIONAL_LABEL_AR",
    "BracketsError",
    "corporate_tax",
    "load_brackets_pack",
    "natural_person_tax",
    "provisional_banner_ar",
]

PACK_PATH = Path(__file__).parent / "data" / "eg-income-91-2005.json"
PROVISIONAL_LABEL_AR = "مؤقت غير موثّق"
REVIEW_AR = "تحتاج مراجعة مهني"
ZERO = Decimal("0")


class BracketsError(ValueError):
    """Raised when a bracket figure cannot be produced from the stored rules."""


def load_brackets_pack(path: str | Path = PACK_PATH) -> RulePack:
    """The validated brackets pack."""
    return load_pack(path)


def _raw(pack: RulePack | None = None) -> dict[str, Any]:
    """The brackets block from the pack the caller passed, or from the shipped one.

    Reading the default path regardless of the pack given would answer with the
    shipped file's table under a corrected pack's version string.
    """
    if pack is not None and pack.raw:
        return dict(pack.raw)
    loaded: dict[str, Any] = json.loads(PACK_PATH.read_text(encoding="utf-8"))
    return loaded


def _rule(raw: Mapping[str, Any], rule_id: str) -> Mapping[str, Any]:
    rules: list[Mapping[str, Any]] = list(raw.get("rules") or ())
    for rule in rules:
        if rule.get("rule_id") == rule_id:
            return rule
    raise BracketsError(f"the pack has no rule {rule_id!r}")


def _rate_entry(raw: Mapping[str, Any], kind: str) -> Mapping[str, Any]:
    rates: list[Mapping[str, Any]] = list(raw.get("rates") or ())
    for entry in rates:
        if entry.get("kind") == kind:
            return entry
    raise BracketsError(f"the pack has no {kind!r} rate")


def _amount(value: Any, field: str) -> Decimal:
    number = as_decimal(value, field=field)
    if number < ZERO:
        raise BracketsError(f"{field} is negative")
    return number


def _schedule(schedules: Sequence[Mapping[str, Any]], value: Decimal) -> Mapping[str, Any]:
    hits = [
        entry
        for entry in schedules
        if value > Decimal(str(entry["above_egp"]))
        and (entry.get("up_to_egp") is None or value <= Decimal(str(entry["up_to_egp"])))
    ]
    if len(hits) != 1:
        raise BracketsError(f"the table has {len(hits)} schedules covering {value}")
    return hits[0]


def provisional_banner_ar(result: Mapping[str, Any]) -> str:
    """The line a screen or a report must show for a provisional figure."""
    if not result.get("provisional"):
        return ""
    reason = str(result.get("provisional_reason_ar") or "")
    return f"{PROVISIONAL_LABEL_AR}: {reason}".strip()


def _refuse_if_final(require_final: bool, provisional: bool, kind: str) -> None:
    if require_final and provisional:
        raise BracketsError(
            f"{kind} rests on a source that is not an official stored text; "
            "it is provisional and cannot be used as a final figure"
        )


def _exemption(raw: Mapping[str, Any]) -> Mapping[str, Any]:
    """The Article 13 personal exemption as the pack declares it, refused by name."""
    for entry in raw.get("thresholds") or ():
        if entry.get("kind") == "personal_exemption_egp":
            return dict(entry)
    raise BracketsError("the pack declares no 'personal_exemption_egp' threshold")


def _exemption_note(exemption: Mapping[str, Any], applied: bool, exempted: Decimal) -> str:
    """The line a screen or a report must show about the Article 13 exemption."""
    amount = exemption["value"]
    if applied:
        return (
            f"طُبّق إعفاء المادة 13 بمبلغ {amount} جنيه قبل جدول المادة 8 بناءً على طلب صريح، "
            f"والمبلغ المخصوم {exempted} جنيه."
        )
    return (
        f"إعفاء المادة 13 بمبلغ {amount} جنيه (المادة 13 بند 1) **مش مطبّق**: النص يذكر الإعفاء "
        "ولا يحسم هل يُخصم قبل جدول المادة 8 أم أن شريحة 0% حتى 40,000 جنيه تغني عنه، "
        "فتطبيقه محتاج تأكيد المراجع (apply_article13_exemption)."
    )


def natural_person_tax(
    income: Any,
    *,
    period_end: date,
    settings: MoneySettings | None = None,
    pack: RulePack | None = None,
    require_final: bool = False,
    apply_article13_exemption: bool = False,
) -> dict[str, Any]:
    """Tax on a natural person's annual net income for a period ending ``period_end``.

    The net income is first rounded down to the nearest ten pounds, as Article 8
    requires, then the schedule that covers it applies from the first pound. A
    period ending before the table's first covered period is refused.

    ``apply_article13_exemption`` decides one question the stored text does not:
    Article 13 grants a 20,000-pound personal exemption, and Article 8's own
    table already starts at zero up to 40,000. Whether the exemption comes off
    the income before the table is a professional's call, so the default is to
    leave it out and say so in ``article13_note_ar``. Nothing here guesses it.
    """
    loaded = pack or load_brackets_pack()
    raw = _raw(loaded)
    block = raw["natural_person"]
    first = date.fromisoformat(str(block["first_period_end"]))
    if period_end < first:
        raise BracketsError(
            "the table covers periods ending "
            f"{first.isoformat()} and later, not {period_end.isoformat()}"
        )
    provisional = False
    _refuse_if_final(require_final, provisional, "the bracket table")
    given = _amount(income, "income")
    cfg = settings or MoneySettings()
    exemption = _exemption(raw)
    exempted = ZERO
    if apply_article13_exemption:
        exempted = min(Decimal(str(exemption["value"])), given)
    step = Decimal(str(block["rounding_step_egp"]))
    base = ((given - exempted) / step).to_integral_value(rounding=ROUND_FLOOR) * step
    rule = _rule(raw, "eg-income-art8-brackets")
    schedule = _schedule(block["schedules"], base) if base > ZERO else block["schedules"][0]
    exact = ZERO
    slices: list[dict[str, Any]] = []
    for piece in schedule["slices"]:
        low = Decimal(str(piece["from"]))
        high = None if piece.get("to") is None else Decimal(str(piece["to"]))
        if base <= low:
            continue
        portion = (base if high is None else min(base, high)) - low
        if portion <= ZERO:
            continue
        rate = Decimal(str(piece["rate"]))
        exact += portion * rate
        slices.append(
            {
                "from": str(low),
                "to": None if high is None else str(high),
                "rate": str(rate),
                "base": str(portion),
                "tax": str(cfg.round(portion * rate)),
            }
        )
    tax = cfg.round(exact)
    return {
        "kind": "natural_person",
        "base": str(base),
        "income_given": str(given),
        "rate": None,
        "tax": str(tax),
        "schedule": schedule["id"],
        "slices": slices,
        "source_id": rule["source_id"],
        "citation": rule["citation"],
        "pack": f"{loaded.pack_id}@{loaded.version}",
        "provisional": provisional,
        "provisional_label_ar": "",
        "provisional_reason_ar": None,
        "review_note_ar": REVIEW_AR,
        "rounding_note_ar": f"صافي الدخل قُرب لأقرب {block['rounding_step_egp']} جنيه أقل",
        "article13_exemption_egp": str(exemption["value"]),
        "article13_applied": apply_article13_exemption,
        "article13_exempted": str(exempted),
        "article13_source_id": exemption["source_id"],
        "article13_citation": exemption["citation"],
        "article13_note_ar": _exemption_note(exemption, apply_article13_exemption, exempted),
        "open_questions_ar": list(raw.get("open_questions_ar") or ()),
    }


def corporate_tax(
    profit: Any,
    *,
    period_end: date,
    settings: MoneySettings | None = None,
    pack: RulePack | None = None,
    require_final: bool = False,
) -> dict[str, Any]:
    """Tax on a legal person's annual net profit, marked provisional.

    The rate has no stored official text behind it yet, so the result says so and
    ``require_final=True`` refuses to produce it.
    """
    loaded = pack or load_brackets_pack()
    raw = _raw(loaded)
    entry = _rate_entry(raw, "corporate")
    provisional = bool(entry.get("provisional"))
    _refuse_if_final(require_final, provisional, "the corporate rate")
    base = _amount(profit, "profit")
    rate = loaded.rate_on("corporate", period_end).rate
    cfg = settings or MoneySettings()
    return {
        "kind": "corporate",
        "base": str(base),
        "rate": str(rate),
        "tax": str(cfg.round(base * rate)),
        "source_id": str(entry["source_id"]),
        "citation": str(entry.get("citation", "")),
        "pack": f"{loaded.pack_id}@{loaded.version}",
        "provisional": provisional,
        "provisional_label_ar": PROVISIONAL_LABEL_AR if provisional else "",
        "provisional_reason_ar": entry.get("provisional_reason_ar"),
        "review_note_ar": REVIEW_AR,
    }
