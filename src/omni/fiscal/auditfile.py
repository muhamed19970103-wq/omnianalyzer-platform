"""Audit-file readiness: what a file has, and what it is missing.

A checklist is data: each required item has a key and a description. The
readiness check reports, for every item, whether it is present, and for every
missing item what the consequence is. Readiness is the share of items present,
and the report never rounds a missing item into a pass.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

__all__ = ["DEFAULT_CHECKLIST", "readiness"]

DEFAULT_CHECKLIST: tuple[tuple[str, str], ...] = (
    ("trial_balance", "ميزان المراجعة"),
    ("general_ledger", "دفتر الأستاذ العام"),
    ("bank_statements", "كشوف الحسابات البنكية"),
    ("bank_reconciliation", "مطابقة بنكية موقعة"),
    ("vat_returns", "إقرارات ضريبة القيمة المضافة"),
    ("sales_invoices", "فواتير البيع"),
    ("purchase_invoices", "فواتير الشراء"),
    ("withholding_summary", "ملخص الخصم والإضافة"),
    ("related_party_list", "قائمة الأطراف المرتبطة"),
    ("sod_matrix", "مصفوفة فصل المهام"),
    ("rule_packs", "حزم القواعد المؤرّخة والمصدرة"),
    ("risk_report", "تقييم المخاطر بأسبابه"),
)


def readiness(
    present: Iterable[str], *, checklist: Iterable[tuple[str, str]] = DEFAULT_CHECKLIST
) -> dict[str, Any]:
    """Report every item as present or missing, with a readiness share.

    An item name the checklist does not know is reported as unknown rather than
    counted, so a typo cannot raise the score.
    """
    known = dict(checklist)
    have = set(present)
    items = [
        {"key": key, "label_ar": label, "present": key in have} for key, label in known.items()
    ]
    unknown = sorted(have - set(known))
    present_count = sum(1 for item in items if item["present"])
    total = len(items)
    share = round(present_count / total * 100, 2) if total else 0.0
    return {
        "items": items,
        "present_count": present_count,
        "missing_count": total - present_count,
        "total": total,
        "readiness_percent": share,
        "missing": [item["key"] for item in items if not item["present"]],
        "unknown_items": unknown,
        "is_ready": present_count == total,
    }
