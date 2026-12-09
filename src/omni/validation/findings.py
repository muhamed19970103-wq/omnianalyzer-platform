"""One finding model for everything the platform refuses to accept silently.

Before this module a failed check was a string in a report, a row violation in a
contract report, a ``Check`` from the checksum validators, or a normalizer's
``None``. They had four different shapes and none of them carried a code, a
severity, an Arabic sentence and a source together, so nothing could be lifted
into a report or an audit trail without being rebuilt.

A :class:`Finding` is that one shape. It names the subject (a field, a row, a
line of an invoice), the code, the severity, the sentence the user reads, the
evidence it is based on, and the rule or the standard it comes from. A
:class:`ValidationReport` collects them and answers the only two questions a
caller asks: is this acceptable, and what do I show the user.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from omni.core.errors import Severity
from omni.validation.codes import CODES, NORMALIZATION_CODES, spec


class _SafeDict(dict[str, Any]):
    """Keep a placeholder the caller did not fill instead of raising."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _fill(template: str, values: Mapping[str, Any]) -> str:
    return template.format_map(_SafeDict(values))


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing the platform will not accept silently."""

    code: str
    severity: Severity
    subject: str
    message_ar: str
    message_en: str
    remediation_ar: str
    evidence: Mapping[str, str] = field(default_factory=dict)
    rule_id: str | None = None
    source: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report, the ledger and the interface."""
        return {
            "code": self.code,
            "severity": self.severity.value,
            "subject": self.subject,
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "remediation_ar": self.remediation_ar,
            "evidence": dict(self.evidence),
            "rule_id": self.rule_id,
            "source": self.source,
        }

    def explain_ar(self) -> str:
        """One Arabic paragraph: the finding, its evidence and the fix."""
        parts = [f"{self.code} ({self.severity.value}) — {self.subject}: {self.message_ar}"]
        if self.evidence:
            shown = "، ".join(f"{key}={value}" for key, value in self.evidence.items())
            parts.append(f"الدليل: {shown}.")
        parts.append(f"ما تفعله: {self.remediation_ar}.")
        if self.source:
            parts.append(f"المصدر: {self.source}.")
        return " ".join(parts)


def finding(
    code: str,
    *,
    subject: str,
    rule_id: str | None = None,
    source: str | None = None,
    **evidence: Any,
) -> Finding:
    """Build a finding from its code and the evidence that raised it."""
    item = spec(code)
    values = {key: str(value) for key, value in evidence.items()}
    return Finding(
        code=item.code,
        severity=item.severity,
        subject=subject,
        message_ar=_fill(item.message_ar, values),
        message_en=_fill(item.message_en, values),
        remediation_ar=item.remediation_ar,
        evidence=values,
        rule_id=rule_id,
        source=source or item.source,
    )


def lift(
    reason_code: str,
    *,
    subject: str,
    rule_id: str | None = None,
    detail: str = "",
    **evidence: Any,
) -> Finding:
    """Turn a normalization refusal into a validation finding.

    The normalization layer refuses a value with an ``OMNI-NRM`` code; the report
    speaks ``OMNI-VAL``. The mapping is declared in one table, so a new refusal
    without a finding code fails a test instead of disappearing from the report.
    """
    code = NORMALIZATION_CODES.get(reason_code)
    if code is None:
        raise KeyError(f"normalization code {reason_code!r} has no validation finding code")
    if detail:
        evidence.setdefault("detail", detail)
    return finding(code, subject=subject, rule_id=rule_id, **evidence)


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Every finding from one pass over one subject."""

    subject: str
    findings: tuple[Finding, ...] = ()

    @property
    def ok(self) -> bool:
        """True when nothing at error or fatal level was found."""
        return not any(
            item.severity in {Severity.ERROR, Severity.FATAL} for item in self.findings
        )

    @property
    def errors(self) -> tuple[Finding, ...]:
        """The findings that make the data unacceptable."""
        return tuple(
            item for item in self.findings if item.severity in {Severity.ERROR, Severity.FATAL}
        )

    @property
    def warnings(self) -> tuple[Finding, ...]:
        """The findings a reviewer should look at but which do not block."""
        return tuple(item for item in self.findings if item.severity is Severity.WARNING)

    def by_code(self) -> dict[str, int]:
        """Count the findings per code."""
        counts: dict[str, int] = {}
        for item in self.findings:
            counts[item.code] = counts.get(item.code, 0) + 1
        return counts

    def extend(self, other: ValidationReport) -> ValidationReport:
        """Combine two reports over the same subject."""
        return ValidationReport(self.subject, (*self.findings, *other.findings))

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "subject": self.subject,
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "by_code": self.by_code(),
            "findings": [item.to_dict() for item in self.findings],
        }

    def arabic_summary(self) -> str:
        """One Arabic paragraph a person can read at the top of a report."""
        if not self.findings:
            return f"{self.subject}: لا ملاحظات."
        state = "مقبول" if self.ok else "غير مقبول"
        return (
            f"{self.subject}: {state}، {len(self.errors)} خطأ و{len(self.warnings)} تحذير "
            f"من {len(self.findings)} ملاحظة."
        )

    def explain_ar(self) -> str:
        """The summary followed by one paragraph per finding."""
        return "\n".join([self.arabic_summary(), *(item.explain_ar() for item in self.findings)])


def report(subject: str, *findings: Finding) -> ValidationReport:
    """Collect findings into a report, dropping nothing."""
    return ValidationReport(subject=subject, findings=tuple(findings))


def registered_codes() -> tuple[str, ...]:
    """Every code this layer can raise, for the tests and the appendix."""
    return tuple(CODES)
