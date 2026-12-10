"""Checksum validators as findings, with the difference between wrong and unknown.

The algorithms themselves live in :mod:`omni.rules.checksums` and are not copied
here: an IBAN check that exists twice is an IBAN check that will disagree with
itself one day. What this module adds is the answer the report needs:

* the finding code and an Arabic sentence, because the validator's own reasons
  are English and a user reading an Arabic report must not meet a half sentence,
* the severity that separates "this number is wrong" from "this number cannot be
  checked here", because an IBAN of a country with no registered length is not a
  forged IBAN, and calling it one is a false accusation,
* a note when the validator could only prove the shape.

The English reason is kept in the evidence as ``detail_en`` so a developer or an
auditor can see exactly which test failed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Final

from omni.rules.checksums import VALIDATORS, Check, validate
from omni.validation.findings import Finding, ValidationReport, finding, report

#: The kinds this layer exposes, straight from the rules module.
IDENTIFIER_KINDS: Final[tuple[str, ...]] = tuple(VALIDATORS)

#: Reasons that mean "the check could not run", not "the number is wrong".
UNVERIFIABLE: Final[tuple[str, ...]] = ("no length is registered", "no validator named")

#: The validator's English reasons, in Arabic. Order matters: the first match wins.
TRANSLATIONS: Final[tuple[tuple[str, str], ...]] = (
    ("shorter than any IBAN", "أقصر من أي رقم IBAN"),
    ("the first two characters are not a country code", "أول حرفين ليسا رمز دولة"),
    ("no length is registered", "طول الدولة غير مسجل في جدول التحقق"),
    ("the body has a character an IBAN cannot contain", "فيه محرف لا يصلح في IBAN"),
    ("the mod-97 checksum does not match", "بصمة mod-97 لا تطابق"),
    ("fewer than eight digits", "أقل من ثمانية أرقام"),
    ("the Luhn checksum does not match", "بصمة Luhn لا تطابق"),
    ("an EAN has 8 or 13 digits", "رقم EAN من 8 أو 13 رقمًا"),
    ("the check digit should be", "رقم التحقق يجب أن يكون"),
    ("an Egyptian TRN is nine digits", "الرقم الضريبي المصري تسعة أرقام"),
    ("a Saudi VAT number is 15 digits", "الرقم الضريبي السعودي 15 رقمًا"),
    ("a Saudi VAT number starts and ends with 3", "الرقم الضريبي السعودي يبدأ وينتهي بـ3"),
    ("a UAE TRN is 15 digits", "الرقم الضريبي الإماراتي 15 رقمًا"),
    ("shape only", "تحقق الشكل فقط"),
    ("no validator named", "لا يوجد تحقق بهذا الاسم"),
)


def arabic_reason(reason: str) -> str:
    """Translate a validator's reason; an unknown reason is quoted, not dropped."""
    for marker, text in TRANSLATIONS:
        if marker in reason:
            digits = re.search(r"(\d+)", reason.split(marker, 1)[1])
            return f"{text} {digits.group(1)}" if digits and text.endswith("يكون") else text
    return reason


#: The normalization rule each identifier kind is governed by, when the catalogue
#: names one. A finding that names its rule can be traced back to the sentence the
#: user is shown beside the value.
RULE_FOR_KIND: Final[dict[str, str]] = {"iban": "N-VAL-01"}


def _finding_for(check: Check, subject: str) -> Finding | None:
    if check.ok:
        if "shape only" in check.reason:
            return finding(
                "OMNI-VAL-043",
                subject=subject,
                kind=check.kind,
                rule_id=RULE_FOR_KIND.get(check.kind),
                value=check.value,
                detail=arabic_reason(check.reason),
                detail_en=check.reason,
            )
        return None
    if any(marker in check.reason for marker in UNVERIFIABLE):
        if "no validator named" in check.reason:
            return finding(
                "OMNI-VAL-042",
                subject=subject,
                kind=check.kind,
                rule_id=RULE_FOR_KIND.get(check.kind),
            )
        return finding(
            "OMNI-VAL-041",
            subject=subject,
            kind=check.kind,
            rule_id=RULE_FOR_KIND.get(check.kind),
            value=check.value,
            detail=arabic_reason(check.reason),
            detail_en=check.reason,
        )
    return finding(
        "OMNI-VAL-040",
        subject=subject,
        kind=check.kind,
        rule_id=RULE_FOR_KIND.get(check.kind),
        value=check.value,
        detail=arabic_reason(check.reason),
        detail_en=check.reason,
    )


def validate_identifier(kind: str, value: str, *, subject: str | None = None) -> ValidationReport:
    """Check one identifier and return a report with at most one finding."""
    label = subject or f"{kind}:{value[:12]}"
    item = _finding_for(validate(kind, value), label)
    return report(label, *((item,) if item is not None else ()))


def validate_column(
    rows: Iterable[Mapping[str, object]],
    field_name: str,
    kind: str,
    *,
    subject: str = "table",
) -> ValidationReport:
    """Check one identifier column, naming the row that fails."""
    found: list[Finding] = []
    for index, row in enumerate(rows):
        value = row.get(field_name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        item = _finding_for(validate(kind, str(value)), f"{subject}[{index}].{field_name}")
        if item is not None:
            found.append(item)
    return report(subject, *found)
