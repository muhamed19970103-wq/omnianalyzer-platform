"""The licence this process is running under, and the guard that reads it.

The window installs its status here when the badges are attached. Library and
test use install nothing, so the guard stays open there; once the interface has
installed a status, every guarded entry point refuses a feature the status does
not grant, with the licence's own Arabic reason.
"""

from __future__ import annotations

from omni.commercial.activation import LicenceStatus, require
from omni.licensing.models import Feature

_current: LicenceStatus | None = None


def install(status: LicenceStatus | None) -> None:
    """Make ``status`` the licence of this process; ``None`` removes the gate."""
    global _current  # noqa: PLW0603
    _current = status


def current() -> LicenceStatus | None:
    """The installed status, or ``None`` when no interface installed one."""
    return _current


def guard(feature: Feature) -> None:
    """Raise FeatureNotLicensedError when an installed licence refuses ``feature``."""
    if _current is not None:
        require(_current, feature)
