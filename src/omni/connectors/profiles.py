"""Where a database lives, and the fact that its password is not in this file.

A profile is the record the interface edits and a project saves: engine, host,
port, database, user, schema and the extra connect options. The password is not a
field. It is stored under a reference (``secret_ref``) in the encrypted secret
store, and the profile carries only that reference, so a profile written to a
project file, a log line, a report or an audit record never holds the credential.

``PROFILE_FIELDS`` is the form described as data, so the connection screen builds
its inputs from this module instead of hard-coding a second list that drifts from
the engines that actually exist.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Final
from urllib.parse import parse_qsl, unquote, urlsplit

from omni.connectors.base import ConnectorError

MAX_PORT: Final[int] = 65_535
MIN_PORT: Final[int] = 1


class Engine(StrEnum):
    """The database engines this build can read."""

    SQLITE = "sqlite"
    POSTGRES = "postgres"
    MYSQL = "mysql"
    SQLSERVER = "sqlserver"
    ORACLE = "oracle"


#: The port a profile uses when the user leaves the field empty.
DEFAULT_PORTS: Final[dict[str, int]] = {
    Engine.POSTGRES: 5432,
    Engine.MYSQL: 3306,
    Engine.SQLSERVER: 1433,
    Engine.ORACLE: 1521,
}

#: What the interface shows in the engine list.
ENGINE_LABELS_AR: Final[dict[str, str]] = {
    Engine.SQLITE: "SQLite (ملف على الجهاز)",
    Engine.POSTGRES: "PostgreSQL",
    Engine.MYSQL: "MySQL / MariaDB",
    Engine.SQLSERVER: "SQL Server",
    Engine.ORACLE: "Oracle",
}

#: The database each engine shows before the user types one.
ENGINE_DATABASE_LABELS_AR: Final[dict[str, str]] = {
    Engine.SQLITE: "مسار ملف قاعدة البيانات",
    Engine.POSTGRES: "اسم قاعدة البيانات",
    Engine.MYSQL: "اسم قاعدة البيانات",
    Engine.SQLSERVER: "اسم قاعدة البيانات",
    Engine.ORACLE: "اسم الخدمة (service name) أو SID",
}

#: URL schemes a user may paste, and the engine each one means.
URL_SCHEMES: Final[dict[str, str]] = {
    "sqlite": Engine.SQLITE,
    "postgres": Engine.POSTGRES,
    "postgresql": Engine.POSTGRES,
    "mysql": Engine.MYSQL,
    "mariadb": Engine.MYSQL,
    "mssql": Engine.SQLSERVER,
    "sqlserver": Engine.SQLSERVER,
    "oracle": Engine.ORACLE,
}


class FieldKind(StrEnum):
    """What kind of input a form field needs."""

    TEXT = "text"
    PORT = "port"
    PATH = "path"
    PASSWORD = "password"  # noqa: S105 - a field kind, not a credential
    SECRET = "secret"  # noqa: S105 - a field kind, not a credential


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One input on the connection screen, described as data."""

    key: str
    label_ar: str
    kind: FieldKind
    required: bool = False
    default: str = ""
    hint_ar: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the interface."""
        return {
            "key": self.key,
            "label_ar": self.label_ar,
            "kind": str(self.kind),
            "required": self.required,
            "default": self.default,
            "hint_ar": self.hint_ar,
        }


#: The fields the connection screen shows, in order. ``password`` is not stored on
#: the profile: the screen hands it to :class:`~omni.connectors.secrets.SecretStore`
#: and keeps only the reference it returns.
PROFILE_FIELDS: Final[tuple[FieldSpec, ...]] = (
    FieldSpec(
        key="engine",
        label_ar="نوع قاعدة البيانات",
        kind=FieldKind.TEXT,
        required=True,
        default=Engine.POSTGRES,
    ),
    FieldSpec(
        key="host",
        label_ar="الخادم (host)",
        kind=FieldKind.TEXT,
        hint_ar="اسم الخادم أو عنوانه، مثل db.example.com أو 192.168.1.10",
    ),
    FieldSpec(
        key="port",
        label_ar="المنفذ (port)",
        kind=FieldKind.PORT,
        hint_ar="اتركه فارغًا لاستخدام المنفذ الافتراضي",
    ),
    FieldSpec(
        key="database",
        label_ar="قاعدة البيانات",
        kind=FieldKind.TEXT,
        hint_ar="لملف SQLite: مسار الملف كاملًا",
    ),
    FieldSpec(key="user", label_ar="المستخدم", kind=FieldKind.TEXT),
    FieldSpec(
        key="password",
        label_ar="كلمة السر",
        kind=FieldKind.PASSWORD,
        hint_ar="تُحفظ مشفّرة على هذا الجهاز، ولا تُكتب في ملف المشروع",
    ),
    FieldSpec(
        key="schema",
        label_ar="المخطط (schema)",
        kind=FieldKind.TEXT,
        hint_ar="اتركه فارغًا لاستخدام المخطط الافتراضي للمستخدم",
    ),
    FieldSpec(
        key="options",
        label_ar="خيارات إضافية",
        kind=FieldKind.TEXT,
        hint_ar="مفاتيح وقيم مفصولة بفاصلة منقوطة، مثل sslmode=require",
    ),
)


@dataclass(frozen=True, slots=True)
class ConnectionProfile:
    """One saved connection, without its password."""

    engine: str = Engine.SQLITE
    host: str = ""
    port: int | None = None
    database: str = ""
    user: str = ""
    secret_ref: str = ""
    schema: str = ""
    options: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Refuse an engine nobody implements, a port out of range, or a missing path."""
        if self.engine not in set(Engine):
            raise ConnectorError(
                "the connection profile names an unknown engine",
                code="OMNI-CON-040",
                context={"engine": self.engine, "known": [str(item) for item in Engine]},
            )
        if self.port is not None and not MIN_PORT <= int(self.port) <= MAX_PORT:
            raise ConnectorError(
                "the port is outside the range a socket can use",
                code="OMNI-CON-041",
                context={"port": self.port, "min": MIN_PORT, "max": MAX_PORT},
            )
        if self.engine == Engine.SQLITE and not str(self.database).strip():
            raise ConnectorError(
                "the SQLite profile needs the path of the database file",
                code="OMNI-CON-042",
                context={"engine": self.engine},
            )

    @property
    def effective_port(self) -> int | None:
        """The port the driver will be told: the profile's, or the engine's default."""
        return self.port if self.port is not None else DEFAULT_PORTS.get(self.engine)

    @property
    def label_ar(self) -> str:
        """The engine's name in Arabic, as the interface shows it."""
        return ENGINE_LABELS_AR.get(self.engine, self.engine)

    def to_dict(self) -> dict[str, Any]:
        """Serialise the profile. There is no password field to leak."""
        return {
            "engine": self.engine,
            "host": self.host,
            "port": self.port,
            "database": self.database,
            "user": self.user,
            "secret_ref": self.secret_ref,
            "schema": self.schema,
            "options": dict(self.options),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ConnectionProfile:
        """Rebuild a profile from :meth:`to_dict` output."""
        options = data.get("options") or {}
        if not isinstance(options, Mapping):
            raise ConnectorError(
                "the connection options must be a mapping of name to value",
                code="OMNI-CON-043",
                context={"type": type(options).__name__},
            )
        port = data.get("port")
        return cls(
            engine=str(data.get("engine") or Engine.SQLITE),
            host=str(data.get("host") or ""),
            port=_port_value(port),
            database=str(data.get("database") or ""),
            user=str(data.get("user") or ""),
            secret_ref=str(data.get("secret_ref") or ""),
            schema=str(data.get("schema") or ""),
            options={str(key): str(value) for key, value in options.items()},
        )

    def with_secret(self, ref: str) -> ConnectionProfile:
        """Return a copy that points at ``ref`` in the secret store."""
        return replace(self, secret_ref=ref)

    def describe(self) -> str:
        """A one-line description with no credential in it, for logs and reports."""
        if self.engine == Engine.SQLITE:
            return f"sqlite:{self.database}"
        user = f"{self.user}@" if self.user else ""
        port = f":{self.effective_port}" if self.effective_port else ""
        schema = f"?schema={self.schema}" if self.schema else ""
        return f"{self.engine}://{user}{self.host}{port}/{self.database}{schema}"

    def secret_slot(self) -> str:
        """The reference this profile's password is stored under when it has none."""
        host = self.host or "localhost"
        return f"db:{self.engine}:{self.user or 'anonymous'}@{host}/{self.database}"

    def to_dict_for_log(self) -> dict[str, Any]:
        """The profile as the audit trail may keep it: no secret reference either."""
        data = self.to_dict()
        data.pop("secret_ref", None)
        return data


def _port_value(raw: object, *, source: str = "") -> int | None:
    """Read a port from a form field or a URL, naming the value that is not one.

    A port arrives from something a person typed. ``urlsplit`` raises a bare
    ``ValueError`` for a port that is not a number and for one outside the range a
    socket can use, and ``int("abc")`` does the same, so both are turned into the
    connector's own refusal here instead of reaching the interface as a Python
    traceback.
    """
    if raw is None or raw == "":
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise ConnectorError(
            "the port is not a number",
            code="OMNI-CON-041",
            context={"port": str(raw)[:40], "source": source[:200]},
        ) from exc
    if not MIN_PORT <= value <= MAX_PORT:
        raise ConnectorError(
            "the port is outside the range a socket can use",
            code="OMNI-CON-041",
            context={"port": value, "min": MIN_PORT, "max": MAX_PORT},
        )
    return value


def parse_options(text: str) -> dict[str, str]:
    """Read ``key=value; key=value`` from one form field.

    The separators are ``;`` and newlines, because a connect option value may
    contain a comma (``ApplicationIntent=ReadOnly,MultiSubnetFailover=True``).
    """
    options: dict[str, str] = {}
    for chunk in text.replace("\n", ";").split(";"):
        piece = chunk.strip()
        if not piece:
            continue
        key, _, value = piece.partition("=")
        key = key.strip()
        if not key:
            raise ConnectorError(
                "a connection option has no name",
                code="OMNI-CON-044",
                context={"text": piece},
            )
        options[key] = value.strip()
    return options


def format_options(options: Mapping[str, str]) -> str:
    """Render options back into the one form field."""
    return "; ".join(f"{key}={value}" for key, value in options.items())


def profile_from_url(url: str) -> tuple[ConnectionProfile, str | None]:
    """Read a connection URL into a profile and the password it carried.

    The password is returned separately, never inside the profile: the caller
    hands it to the secret store and keeps the reference. Used by the integration
    tests, whose connection string arrives in an environment variable, and by the
    "paste a connection string" path on the connection screen.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    engine = URL_SCHEMES.get(scheme)
    if engine is None:
        raise ConnectorError(
            "the connection string uses an unknown scheme",
            code="OMNI-CON-045",
            context={"scheme": scheme, "known": sorted(URL_SCHEMES)},
        )
    if engine == Engine.SQLITE:
        path = unquote(parts.path or parts.netloc)
        return ConnectionProfile(engine=engine, database=path), None
    password = unquote(parts.password) if parts.password else None
    options = dict(parse_qsl(parts.query, keep_blank_values=True))
    database = unquote(parts.path.lstrip("/"))
    try:
        raw_port = parts.port
    except ValueError as exc:
        raise ConnectorError(
            "the port in the connection string is not a number a socket can use",
            code="OMNI-CON-041",
            context={"port": parts.netloc.rsplit(":", 1)[-1][:20], "source": url[:200]},
        ) from exc
    profile = ConnectionProfile(
        engine=engine,
        host=unquote(parts.hostname or ""),
        port=_port_value(raw_port, source=url),
        database=database,
        user=unquote(parts.username or ""),
        options=options,
    )
    return profile, password
