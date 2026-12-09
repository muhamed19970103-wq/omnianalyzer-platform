"""Gating an import from a server database behind the licence that pays for it.

The connector itself answers "may this server be read". This module answers the
other question the product asks before a row leaves the server: does the licence
on this installation grant importing from server databases at all.

The gate is the product's own one (:mod:`omni.licensing`), not a second scheme:
the feature is :attr:`~omni.licensing.Feature.CONNECTORS`, which
:data:`~omni.licensing.EDITION_FEATURES` grants to Professional and Enterprise,
so a Trial or Standard licence is refused with the licence's own Arabic reason.
SQLite stays open: it is a file on this machine, not an import from a server.

Nothing here reads the licence by itself unless asked. ``current_guard()`` is
what the connector asks, and its default is the open edition, which grants
nothing: with no licence installed, a server engine is refused and the message
says so. ``install_guard`` takes the enforcer the caller verified, and
``guard_from_environment`` builds one from ``OMNI_LICENCE_FILE`` and
``OMNI_LICENCE_KEYS`` for a run that has no other wiring.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

from omni.connectors.base import ConnectorError
from omni.connectors.profiles import Engine
from omni.licensing import EDITION_FEATURES, Edition, Enforcer, Feature, LicenceCheck, LicenceState
from omni.licensing.keys import TrustedKeys
from omni.licensing.models import LicenceClaims

#: The licence feature that pays for importing from a server database.
LICENCE_FEATURE: Final[Feature] = Feature.CONNECTORS
#: The taxonomy code of a refusal, in the connector series so a log line groups it.
LICENCE_CODE: Final[str] = "OMNI-CON-080"
#: Engines that stay open without a licence: a local file the user already owns.
FREE_ENGINES: Final[frozenset[str]] = frozenset({Engine.SQLITE.value})
#: The editions that grant the feature, named for the message the user reads.
GRANTING_EDITIONS: Final[tuple[str, ...]] = tuple(
    edition.value for edition in Edition if LICENCE_FEATURE in EDITION_FEATURES[edition]
)
#: Where the licence file is read from when no enforcer was installed.
LICENCE_FILE_ENV: Final[str] = "OMNI_LICENCE_FILE"
#: Where the trusted public keys are read from when no enforcer was installed.
LICENCE_KEYS_ENV: Final[str] = "OMNI_LICENCE_KEYS"
#: The key folder the desktop app uses when the environment names none.
DEFAULT_KEYS_FOLDER: Final[tuple[str, str]] = (".omnianalyzer", "keys")


class ConnectorNotLicensedError(ConnectorError):
    """Raised when the licence does not grant importing from a server database."""

    def __init__(self, engine: str, check: LicenceCheck) -> None:
        """Carry the engine, the licence state and the licence's own reason."""
        super().__init__(
            f"استيراد البيانات من {engine} مش متاح في ترخيصك: {check.message_ar}",
            code=LICENCE_CODE,
            context={
                "engine": engine,
                "state": check.state.value,
                "feature": LICENCE_FEATURE.value,
                "granting_editions": list(GRANTING_EDITIONS),
            },
        )
        self.engine = engine
        self.check = check


@dataclass(frozen=True)
class DatabaseImportGuard:
    """The licence this run may import server data under."""

    enforcer: Enforcer
    free_engines: frozenset[str] = FREE_ENGINES

    @classmethod
    def open_edition(cls) -> DatabaseImportGuard:
        """A guard that grants nothing: the honest state when no licence is given."""
        return cls(Enforcer.open_edition())

    @classmethod
    def unrestricted(cls) -> DatabaseImportGuard:
        """A guard that grants the feature without a file.

        For tests, and for a build sold without this gate. Nothing in the product
        installs it: a real run installs a verified enforcer or keeps the open
        edition.
        """
        check = LicenceCheck(
            state=LicenceState.VALID,
            message_ar="حارس الترخيص مش مفعّل في التشغيل ده.",
            claims=LicenceClaims(
                licence_id="UNRESTRICTED",
                holder="unrestricted",
                edition=Edition.ENTERPRISE,
                issued=date.min,
                expires=date.max,
            ),
            features=frozenset({LICENCE_FEATURE}),
        )
        return cls(Enforcer(check))

    @classmethod
    def from_file(
        cls, path: str | Path, trusted: TrustedKeys, *, now: date | None = None
    ) -> DatabaseImportGuard:
        """Verify the licence at ``path`` and hold the answer."""
        return cls(Enforcer.from_file(path, trusted, now=now))

    @property
    def check(self) -> LicenceCheck:
        """What the licence says, as the enforcer holds it."""
        return self.enforcer.check

    def allows(self, engine: str) -> bool:
        """Whether this licence lets the run import from ``engine``."""
        if str(engine) in self.free_engines:
            return True
        return self.enforcer.allows(LICENCE_FEATURE)

    def require(self, engine: str) -> None:
        """Raise :class:`ConnectorNotLicensedError` unless ``engine`` is allowed."""
        if not self.allows(engine):
            raise ConnectorNotLicensedError(str(engine), self.check)

    def status(self) -> dict[str, Any]:
        """The guard as plain data, for a settings screen or a log line."""
        return {
            "feature": LICENCE_FEATURE.value,
            "free_engines": sorted(self.free_engines),
            "granting_editions": list(GRANTING_EDITIONS),
            "state": self.check.state.value,
            "message_ar": self.check.message_ar,
            "edition": self.check.claims.edition.value if self.check.claims else "",
            "features": sorted(feature.value for feature in self.check.features),
        }


@dataclass
class _Installed:
    """The guard this process was handed, when it was handed one."""

    guard: DatabaseImportGuard | None = None


_INSTALLED: Final[_Installed] = _Installed()


def _keys_folder() -> Path:
    """The key folder the environment names, else the desktop app's own."""
    configured = os.environ.get(LICENCE_KEYS_ENV, "").strip()
    if configured:
        return Path(configured)
    return Path.home().joinpath(*DEFAULT_KEYS_FOLDER)


def guard_from_environment() -> DatabaseImportGuard | None:
    """Read the licence the environment names, or ``None`` when it names none.

    A file that is there but does not verify is kept, not dropped: the refusal
    then carries the licence's own reason instead of a generic one.
    """
    configured = os.environ.get(LICENCE_FILE_ENV, "").strip()
    if not configured:
        return None
    folder = _keys_folder()
    trusted = TrustedKeys.from_directory(folder) if folder.is_dir() else TrustedKeys.empty()
    return DatabaseImportGuard.from_file(configured, trusted)


def install_guard(guard: DatabaseImportGuard) -> None:
    """Make ``guard`` the one every connector opened after this call asks."""
    _INSTALLED.guard = guard


def reset_guard() -> None:
    """Forget the installed guard, so the next call asks the environment again."""
    _INSTALLED.guard = None


def current_guard() -> DatabaseImportGuard:
    """The installed guard, else the environment's, else the open edition."""
    if _INSTALLED.guard is not None:
        return _INSTALLED.guard
    from_environment = guard_from_environment()
    if from_environment is not None:
        return from_environment
    return DatabaseImportGuard.open_edition()


@contextmanager
def using_guard(guard: DatabaseImportGuard) -> Iterator[DatabaseImportGuard]:
    """Run the block under ``guard``, then put back the one that was installed."""
    previous = _INSTALLED.guard
    _INSTALLED.guard = guard
    try:
        yield guard
    finally:
        _INSTALLED.guard = previous


#: Kept so a caller can import the state enum without reaching into licensing.
__all__ = [
    "DEFAULT_KEYS_FOLDER",
    "FREE_ENGINES",
    "GRANTING_EDITIONS",
    "LICENCE_CODE",
    "LICENCE_FEATURE",
    "LICENCE_FILE_ENV",
    "LICENCE_KEYS_ENV",
    "ConnectorNotLicensedError",
    "DatabaseImportGuard",
    "current_guard",
    "guard_from_environment",
    "install_guard",
    "reset_guard",
    "using_guard",
]
