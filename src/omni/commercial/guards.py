"""Where a paid surface is refused, in one place.

The badge in the status bar tells the user where the licence stands; this module
is what the rest of the program asks before it does work a licence has to pay
for. It reads the same status the badge shows, so what the screen says and what
the program does cannot drift apart.

A shipped build fails closed. An installation whose licence is missing, expired
or unsigned does no paid work: there is no flag, no argument and no environment
variable that turns a paid surface on for it. A development checkout is left
alone, because a machine that was never activated is where the program is built
and tested; ``OMNI_LICENCE_MODE=production`` forces the strict answer there, and
``OMNI_LICENCE_MODE=development`` forces the lenient one, which is how the tests
prove both directions without touching a real installation.

Two different questions, kept apart on purpose:

* :func:`granted` - what the licence itself grants. A trial grants the core and
  nothing else, an expired licence grants nothing at all.
* :func:`allows` - whether this run may go ahead. It is ``granted`` plus the one
  exception a development checkout gets, so it is the answer a caller wants.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from datetime import date
from typing import Any, Final, TypeVar, cast

from omni.commercial import active
from omni.commercial.activation import LicenceStatus, resolve_status
from omni.core import licence as core_licence
from omni.core.exceptions import OmniError

__all__ = [
    "CLI_EXEMPT",
    "CLI_FEATURES",
    "FEATURE_NAMES",
    "LICENCE_MODE_ENV",
    "PRODUCTION_ENV",
    "UNLICENSED_ENV",
    "FeatureBlockedError",
    "allows",
    "commercial_build",
    "current_status",
    "granted",
    "guard",
    "production_mode",
    "refusal",
    "require",
    "require_cli",
    "require_export",
    "require_ocr",
    "require_plugins",
    "require_schedule",
]

#: Set to ``1`` by the packaged build, and by anything that stands in for one.
PRODUCTION_ENV: Final = "OMNI_PRODUCTION"
#: ``production`` or ``development``: overrides how a run is treated, both ways.
LICENCE_MODE_ENV: Final = "OMNI_LICENCE_MODE"
#: ``1`` keeps a development machine unlicensed even inside a frozen build.
UNLICENSED_ENV: Final = "OMNI_ALLOW_UNLICENSED"

F = TypeVar("F", bound=Callable[..., Any])

#: The name a refusal uses for each feature, in the words the interface shows.
FEATURE_NAMES: Final[dict[str, str]] = {
    "profile": "تحليل البيانات",
    "chart": "الرسوم البيانية",
    "report": "التقارير والتصدير",
    "notebook": "دفاتر التحليل",
    "batch": "التشغيل بالدفعات",
    "schedule": "الجدولة التلقائية",
    "plugins": "الإضافات",
    "connectors": "الربط بالأنظمة",
    "ocr": "التعرف الضوئي على النصوص",
    "api": "واجهة البرمجة",
    "service": "الخدمة الخلفية",
    "audit_export": "تصدير سجل التدقيق",
}

#: The command groups that need no licence: activation itself, and the tools.
CLI_EXEMPT: Final[frozenset[str]] = frozenset({"", "licence", "version", "schema"})

#: Which feature each command line group stands for.
CLI_FEATURES: Final[dict[str, str]] = {
    "analyze": "profile",
    "chart": "chart",
    "report": "report",
    "store": "notebook",
    "project": "notebook",
    "bench": "batch",
    "ingest": "profile",
    "demo": "profile",
}


class FeatureBlockedError(OmniError):
    """Raised when a feature is asked for and this installation may not use it."""

    def __init__(self, feature: str, status: LicenceStatus) -> None:
        """Carry the feature, the licence state, and the reason the user reads."""
        name = FEATURE_NAMES.get(feature, feature)
        super().__init__(
            f"«{name}» مش متاح: {status.message_ar}",
            code="OMNI-LICENCE-002",
            context={"feature": feature, "state": status.state},
        )
        self.feature = feature
        self.status = status


def commercial_build() -> bool:
    """Whether this build carries the gates at all; the office build does not."""
    return core_licence.commercial_build()


def production_mode() -> bool:
    """Whether this run must fail closed on a licence that does not verify."""
    return core_licence.production_mode()


def current_status(
    root: str | os.PathLike[str] | None = None,
    trusted: Any = None,
    *,
    today: date | None = None,
) -> LicenceStatus:
    """Where this installation stands, read the same way the badge reads it."""
    from pathlib import Path  # noqa: PLC0415 - one call, no import cost at module load

    if root is None and trusted is None:
        installed = active.current()
        if installed is not None:
            return installed
    chosen = Path(root) if root is not None else None
    return resolve_status(chosen, trusted, today=today)


def granted(status: LicenceStatus | None = None) -> frozenset[str]:
    """The features the licence itself grants, as plain names."""
    current = status if status is not None else current_status()
    return frozenset(str(getattr(feature, "value", feature)) for feature in current.features)


def refusal(feature: str, *, status: LicenceStatus | None = None) -> str | None:
    """Why this run may not use ``feature``, or ``None`` when it may."""
    if not commercial_build():
        # A build without the commercial flag has no gates: not a licence that
        # happens to pass, but no question asked at all.
        return None
    current = status if status is not None else current_status()
    if feature in granted(current):
        return None
    if current.state == "missing" and not production_mode():
        return None
    return current.message_ar or "مفيش ترخيص ساري على الجهاز ده."


def allows(feature: str, *, status: LicenceStatus | None = None) -> bool:
    """Whether this run may use ``feature``; the question a button asks."""
    return refusal(feature, status=status) is None


def require(feature: str, *, status: LicenceStatus | None = None) -> None:
    """Raise :class:`FeatureBlockedError` unless this run may use ``feature``."""
    current = status if status is not None else current_status()
    if refusal(feature, status=current) is not None:
        raise FeatureBlockedError(feature, current)


def guard(feature: str) -> Callable[[F], F]:
    """A decorator that refuses the wrapped call when ``feature`` is not licensed."""

    def decorate(function: F) -> F:
        @functools.wraps(function)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            require(feature)
            return function(*args, **kwargs)

        return cast("F", wrapped)

    return decorate


def require_export() -> None:
    """Refuse writing a report, a workbook or a chart to disk without a licence."""
    require("report")


def require_schedule() -> None:
    """Refuse the scheduler's decision to run without a licence."""
    require("schedule")


def require_plugins() -> None:
    """Refuse loading third-party plugin code without a licence."""
    require("plugins")


def require_ocr() -> None:
    """Refuse optical recognition without a licence."""
    require("ocr")


def _install_hook() -> None:
    """Let a leaf layer (plugins) ask this module without importing it."""
    core_licence.register(require)


def require_cli(command: str) -> None:
    """Refuse a command line group that needs a licence this installation lacks."""
    if command in CLI_EXEMPT:
        return
    require(CLI_FEATURES.get(command, "profile"))


_install_hook()
