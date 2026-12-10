"""The error and warning taxonomy.

Every failure the platform reports to a user is an :class:`OmniIssue` with a
stable code, a severity, a message in Arabic and English, and the remediation the
user can act on. Codes are registered once, here, so that a report, a log line and
the audit trail all speak the same language.

Code format: ``OMNI-<AREA>-<NNN>`` where AREA is one of
``CORE, VAL, IO, PARSE, DATA, RULE, JOB, SEC, REP, AI``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from omni.core.exceptions import OmniError


class Severity(StrEnum):
    """How an issue affects the run."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    FATAL = "fatal"


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    """A registered error code."""

    code: str
    area: str
    severity: Severity
    message_ar: str
    message_en: str
    remediation_ar: str
    remediation_en: str


def _spec(  # noqa: PLR0917 - the bilingual message pairs are positional by design
    code: str,
    severity: Severity,
    message_ar: str,
    message_en: str,
    remediation_ar: str,
    remediation_en: str,
) -> ErrorSpec:
    return ErrorSpec(
        code=code,
        area=code.split("-")[1],
        severity=severity,
        message_ar=message_ar,
        message_en=message_en,
        remediation_ar=remediation_ar,
        remediation_en=remediation_en,
    )


TAXONOMY: Final[dict[str, ErrorSpec]] = {
    spec.code: spec
    for spec in (
        _spec(
            "OMNI-CORE-001",
            Severity.FATAL,
            "خطأ داخلي غير متوقع",
            "unexpected internal error",
            "أعد المحاولة وصدّر سجل التشخيص",
            "retry and export the diagnostic log",
        ),
        _spec(
            "OMNI-VAL-001",
            Severity.ERROR,
            "قيمة غير صالحة",
            "invalid value",
            "راجع القيمة والوحدة/العملة",
            "check the value and its unit/currency",
        ),
        _spec(
            "OMNI-VAL-014",
            Severity.ERROR,
            "قيمة ليست مبلغًا ماليًا",
            "value is not money",
            "تأكد من تنسيق الأرقام في العمود",
            "check the number format in the column",
        ),
        _spec(
            "OMNI-IO-001",
            Severity.ERROR,
            "تعذّر قراءة الملف",
            "cannot read the file",
            "تأكد من المسار والصلاحيات",
            "check the path and permissions",
        ),
        _spec(
            "OMNI-IO-002",
            Severity.ERROR,
            "تغيّر الملف بعد قراءته",
            "the file changed after reading",
            "أعد فتح الملف؛ المصدر لا يُعدّل",
            "reopen the file; sources are never modified",
        ),
        _spec(
            "OMNI-PARSE-001",
            Severity.ERROR,
            "تعذّر تحليل الملف",
            "cannot parse the file",
            "جرّب فتحه في برنامجه الأصلي وتصديره من جديد",
            "open it in its native app and re-export",
        ),
        _spec(
            "OMNI-PARSE-002",
            Severity.ERROR,
            "الصفحة أكبر من أن تُقرأ ضوئيًا بالدقة المطلوبة",
            "the page is too large to read at the requested dpi",
            "قلّل الدقة (dpi) لهذه الصفحة أو اقرأها على أجزاء",
            "lower the dpi for this page, or read it in parts",
        ),
        _spec(
            "OMNI-DATA-001",
            Severity.ERROR,
            "عمود غير موجود",
            "column does not exist",
            "اختر عمودًا من المخطط",
            "choose a column from the schema",
        ),
        _spec(
            "OMNI-DATA-002",
            Severity.ERROR,
            "نوع غير متوافق في العملية",
            "incompatible type in operation",
            "حوّل النوع صراحة قبل العملية",
            "cast the type explicitly first",
        ),
        _spec(
            "OMNI-RULE-001",
            Severity.ERROR,
            "حزمة قواعد غير صالحة",
            "invalid rule pack",
            "راجع المصادر والتواريخ والاختبارات",
            "check sources, dates and tests",
        ),
        _spec(
            "OMNI-JOB-004",
            Severity.WARNING,
            "أُلغيت المهمة",
            "job cancelled",
            "أعد تشغيل المهمة عند الحاجة",
            "rerun the job when needed",
        ),
        _spec(
            "OMNI-REP-001",
            Severity.ERROR,
            "تعذّر إعادة التشغيل بنفس الناتج",
            "replay produced a different result",
            "لا تُصدَّر النتيجة؛ أبلغ عن الحالة مع سجل العمليات",
            "do not export; report the case with the operation log",
        ),
    )
}


@dataclass(frozen=True, slots=True)
class OmniIssue:
    """One reported issue, ready for the UI, the log and the audit trail."""

    code: str
    severity: Severity
    message_ar: str
    message_en: str
    remediation_ar: str
    remediation_en: str
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def is_blocking(self) -> bool:
        """True when the run cannot continue."""
        return self.severity in {Severity.ERROR, Severity.FATAL}

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the audit trail and the JSON output."""
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "remediation_ar": self.remediation_ar,
            "remediation_en": self.remediation_en,
            "context": dict(sorted(self.context.items())),
        }


def issue(code: str, **context: Any) -> OmniIssue:
    """Build an issue from a registered code."""
    try:
        spec = TAXONOMY[code]
    except KeyError as exc:
        raise OmniError(
            f"unregistered error code {code!r}",
            code="OMNI-CORE-001",
            context={"code": code},
        ) from exc
    return OmniIssue(
        code=spec.code,
        severity=spec.severity,
        message_ar=spec.message_ar,
        message_en=spec.message_en,
        remediation_ar=spec.remediation_ar,
        remediation_en=spec.remediation_en,
        context=context,
    )


class IssueCollector:
    """Collects warnings and errors for one run, in order, with no silent drops."""

    def __init__(self) -> None:
        """Create an empty collector."""
        self._issues: list[OmniIssue] = []

    def add(self, item: OmniIssue) -> None:
        """Record an issue."""
        self._issues.append(item)

    def warn(self, code: str, **context: Any) -> OmniIssue:
        """Record a warning and return it."""
        item = issue(code, **context)
        self._issues.append(item)
        return item

    @property
    def issues(self) -> tuple[OmniIssue, ...]:
        """All recorded issues in order."""
        return tuple(self._issues)

    @property
    def has_blocking(self) -> bool:
        """True when at least one issue blocks the run."""
        return any(item.is_blocking for item in self._issues)

    def summary(self) -> dict[str, int]:
        """Counts per severity."""
        counts = {severity.value: 0 for severity in Severity}
        for item in self._issues:
            counts[item.severity.value] += 1
        return counts
