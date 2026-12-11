"""A hook the leaf layers can ask without importing the commercial layer.

``omni.plugins`` is a leaf: it imports nothing above ``omni.core``, because a
plugin runs in its own process and must never reach into the host. That rule
would otherwise leave the plugin surface ungated, so the gate is a hook instead
of an import: this module holds a checker that the commercial layer registers
when it loads, and it refuses by itself in a shipped build when nothing has
registered at all.

The last part is the point. A leaf that only refuses when someone remembered to
register a checker is a gate that can be forgotten; a leaf that refuses in a
shipped build until a checker says otherwise fails closed.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import Final

from omni.core.exceptions import OmniError

__all__ = [
    "COMMERCIAL_ENV",
    "FeatureRefusedError",
    "check",
    "commercial_build",
    "production_mode",
    "register",
]

#: Set to ``1`` by the packaged build, and by anything that stands in for one.
PRODUCTION_ENV: Final = "OMNI_PRODUCTION"
#: ``production`` or ``development``: overrides how a run is treated, both ways.
LICENCE_MODE_ENV: Final = "OMNI_LICENCE_MODE"
#: ``1`` keeps a development machine unlicensed even inside a frozen build.
UNLICENSED_ENV: Final = "OMNI_ALLOW_UNLICENSED"
#: ``1`` at build time makes the commercial edition: the gates exist and a licence is required.
COMMERCIAL_ENV: Final = "OMNI_COMMERCIAL"
#: The values of the switch that mean "yes".
TRUTHY: Final = frozenset({"1", "true", "yes", "on"})

_checker: Callable[[str], None] | None = None


class FeatureRefusedError(OmniError):
    """Raised by a leaf layer when a feature is refused and no checker explains why."""

    def __init__(self, feature: str) -> None:
        """Carry the feature that was refused."""
        super().__init__(
            f"«{feature}» مش متاح: مفيش ترخيص متحقق على الجهاز ده.",
            code="OMNI-LICENCE-003",
            context={"feature": feature},
        )
        self.feature = feature


def _baked_flag() -> bool | None:
    """The commercial flag burnt into the build, or ``None`` when this is not a build."""
    try:
        from omni_build_flags import COMMERCIAL  # noqa: PLC0415 - only a build carries it
    except Exception:  # a missing module is the answer, not a failure
        return None
    return bool(COMMERCIAL)


def commercial_build() -> bool:
    """Whether this run carries the commercial gates at all.

    The build the office runs is not a commercial one: every feature is open. A
    build made with ``OMNI_COMMERCIAL=1`` bakes that flag into the executable, and
    the baked flag wins over the environment, so an installed copy cannot be
    opened by setting a variable. Outside a frozen build the variable decides,
    which is how the tests run both modes.
    """
    baked = _baked_flag()
    if baked is not None:
        if getattr(sys, "frozen", False):
            return baked
        if os.environ.get(COMMERCIAL_ENV) is None:
            return baked
    return os.environ.get(COMMERCIAL_ENV, "").strip().lower() in TRUTHY


def production_mode() -> bool:
    """Whether this run must fail closed on a licence that does not verify."""
    if not commercial_build():
        return False
    if getattr(sys, "frozen", False):
        # The packaged application is what a customer runs, and the promise in
        # guards.py is that it fails closed: no flag, no argument and no
        # environment variable turns a paid surface on. Reading the variables
        # below in a frozen build broke that promise — anyone with the machine
        # could set OMNI_LICENCE_MODE=development or OMNI_ALLOW_UNLICENSED=1 and
        # open every paid feature.
        return True
    mode = os.environ.get(LICENCE_MODE_ENV, "").strip().lower()
    if mode in {"production", "prod", "strict"}:
        return True
    lenient = mode in {"development", "dev", "off"} or (
        os.environ.get(UNLICENSED_ENV, "").strip() == "1"
    )
    if lenient:
        return False
    if os.environ.get(PRODUCTION_ENV, "").strip() == "1":
        return True
    # A frozen build is the packaged application: there is no developer behind it.
    return bool(getattr(sys, "frozen", False))


def register(checker: Callable[[str], None] | None) -> None:
    """Install the checker the commercial layer answers with; ``None`` removes it."""
    global _checker  # noqa: PLW0603 - one process-wide hook, set once at import
    _checker = checker


def check(feature: str) -> None:
    """Refuse ``feature`` unless the registered checker allows it."""
    if _checker is not None:
        _checker(feature)
        return
    if production_mode():
        raise FeatureRefusedError(feature)
