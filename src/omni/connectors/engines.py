"""The four server engines wired into the registry, and one honest connection test.

Every engine module is importable on a machine where its driver is absent: the
driver is imported when a connector opens, never when the package loads. That is
what lets the connection screen list four engines and say which ones this machine
can actually open, in Arabic, instead of failing at start-up.

``check_connection`` answers the one question the "اختبار الاتصال" button asks: did
the server answer, what version is it, and which read-only guard is on. A failure
comes back as a value with the reason in it, not as a traceback.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Final

from omni.connectors.base import CONNECTORS, ConnectorError
from omni.connectors.dbapi import (
    DEFAULT_BATCH_SIZE,
    DbapiConnector,
    Dialect,
    DriverUnavailableError,
    import_driver,
    scrub,
)
from omni.connectors.licensing import DatabaseImportGuard
from omni.connectors.mysql import DIALECT as MYSQL
from omni.connectors.mysql import ENGINE as MYSQL_ENGINE
from omni.connectors.oracle import DIALECT as ORACLE
from omni.connectors.oracle import ENGINE as ORACLE_ENGINE
from omni.connectors.postgres import DIALECT as POSTGRES
from omni.connectors.postgres import ENGINE as POSTGRES_ENGINE
from omni.connectors.profiles import ConnectionProfile
from omni.connectors.secrets import SecretStore
from omni.connectors.sqlserver import DIALECT as SQLSERVER
from omni.connectors.sqlserver import ENGINE as SQLSERVER_ENGINE

#: Every engine this build can read, by name.
DIALECTS: Final[dict[str, Dialect]] = {
    POSTGRES_ENGINE: POSTGRES,
    MYSQL_ENGINE: MYSQL,
    SQLSERVER_ENGINE: SQLSERVER,
    ORACLE_ENGINE: ORACLE,
}

SERVER_ENGINES: Final[tuple[str, ...]] = tuple(DIALECTS)


@dataclass(frozen=True, slots=True)
class DriverStatus:
    """Whether one engine's driver can be imported on this machine."""

    engine: str
    module: str
    installed: bool
    install: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the interface."""
        return {
            "engine": self.engine,
            "module": self.module,
            "installed": self.installed,
            "install": self.install,
        }


def driver_status() -> tuple[DriverStatus, ...]:
    """Which drivers are installed here, and what to run for the ones that are not."""
    statuses: list[DriverStatus] = []
    for engine, dialect in DIALECTS.items():
        try:
            module = import_driver(dialect.spec)
        except DriverUnavailableError:
            statuses.append(
                DriverStatus(
                    engine=engine,
                    module=dialect.spec.modules[0],
                    installed=False,
                    install=dialect.spec.install,
                )
            )
        else:
            statuses.append(
                DriverStatus(
                    engine=engine,
                    module=str(getattr(module, "__name__", dialect.spec.modules[0])),
                    installed=True,
                    install=dialect.spec.install,
                )
            )
    return tuple(statuses)


@dataclass(frozen=True, slots=True)
class ConnectionTest:
    """The answer to one "اختبار الاتصال" click."""

    ok: bool
    engine: str
    target: str
    elapsed_ms: int
    server_version: str = ""
    guards: tuple[str, ...] = ()
    error: str = ""
    warning: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the interface."""
        return {
            "ok": self.ok,
            "engine": self.engine,
            "target": self.target,
            "elapsed_ms": self.elapsed_ms,
            "server_version": self.server_version,
            "guards": list(self.guards),
            "error": self.error,
            "warning": self.warning,
        }


def create_connector(
    profile: ConnectionProfile,
    *,
    driver: Any = None,
    secret_store: SecretStore | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    allow_float_decimal: bool = False,
    licence_guard: DatabaseImportGuard | None = None,
) -> DbapiConnector:
    """Open a connector for a profile, or explain in Arabic which piece is missing."""
    dialect = DIALECTS.get(profile.engine)
    if dialect is None:
        raise ConnectorError(
            "no connector in this build reads that engine",
            code="OMNI-CON-040",
            context={"engine": profile.engine, "known": sorted(DIALECTS)},
        )
    return DbapiConnector(
        profile=profile,
        dialect=dialect,
        driver=driver,
        secret_store=secret_store,
        batch_size=batch_size,
        allow_float_decimal=allow_float_decimal,
        licence_guard=licence_guard,
    )


def check_connection(
    profile: ConnectionProfile,
    *,
    driver: Any = None,
    secret_store: SecretStore | None = None,
) -> ConnectionTest:
    """Open, ask the server for its version, run one trivial read, and close."""
    started = time.perf_counter()
    try:
        connector = create_connector(profile, driver=driver, secret_store=secret_store)
    except DriverUnavailableError as error:
        return ConnectionTest(
            ok=False,
            engine=profile.engine,
            target=profile.describe(),
            elapsed_ms=0,
            error=scrub(str(error)),
        )
    except Exception as error:
        return ConnectionTest(
            ok=False,
            engine=profile.engine,
            target=profile.describe(),
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            error=scrub(str(error)),
        )
    try:
        version = _server_version(connector)
        connector.count(connector.dialect.health_query)
        guards = connector.guards
        warning = _read_only_warning(connector)
    except Exception as error:
        return ConnectionTest(
            ok=False,
            engine=profile.engine,
            target=profile.describe(),
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            error=scrub(str(error)),
        )
    finally:
        connector.close()
    return ConnectionTest(
        ok=True,
        engine=profile.engine,
        target=profile.describe(),
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        server_version=version,
        guards=guards,
        warning=warning,
    )


#: The engines whose server cannot be told to refuse writes for a session.
NO_SESSION_READ_ONLY: Final[frozenset[str]] = frozenset({"sqlserver"})


def _read_only_warning(connector: DbapiConnector) -> str:
    """An Arabic warning when the server itself would accept a write from this login.

    SQL Server has no read-only session, so the only protection is the login's
    rights. The probe runs real writes inside a transaction that is rolled back;
    when one is accepted the screen must say so instead of showing a green tick.
    """
    if connector.profile.engine not in NO_SESSION_READ_ONLY:
        return ""
    tables = connector.tables()
    if not tables:
        return (
            "تحذير: مفيش جدول أجرّب عليه الكتابة، فمقدرش أثبت إن اللوجين قراءة فقط. "
            "استخدم لوجين بصلاحية db_datareader فقط."
        )
    proof = connector.read_only_proof(tables[0].name)
    if proof.enforced:
        return ""
    return (
        "تحذير: السيرفر قبل محاولة كتابة تجريبية (اتلغت فورًا). SQL Server مالوش جلسة "
        "قراءة فقط؛ استخدم لوجين بصلاحية db_datareader فقط قبل ما تستورد."
    )


def _server_version(connector: DbapiConnector) -> str:
    """Whatever the driver reports as the server's version, if it reports one."""
    connection = connector.connection
    for attribute in ("server_version", "version", "server_version_string"):
        value = getattr(connection, attribute, None)
        if isinstance(value, str) and value:
            return value
    return ""


def _register(engine: str) -> None:
    """Register one engine's factory under its name."""
    dialect = DIALECTS[engine]

    @CONNECTORS.register(engine)
    def factory(
        profile: ConnectionProfile,
        *,
        driver: Any = None,
        secret_store: SecretStore | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        allow_float_decimal: bool = False,
    ) -> DbapiConnector:
        """Build a connector for one saved profile."""
        return DbapiConnector(
            profile=profile,
            dialect=dialect,
            driver=driver,
            secret_store=secret_store,
            batch_size=batch_size,
            allow_float_decimal=allow_float_decimal,
        )


for _engine in SERVER_ENGINES:
    _register(_engine)


def engines_with_drivers() -> tuple[str, ...]:
    """The engines whose driver is installed here."""
    return tuple(status.engine for status in driver_status() if status.installed)
