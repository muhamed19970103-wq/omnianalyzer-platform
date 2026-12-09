"""Read-only access to databases, and the connector surface everything shares.

A connector answers three questions: what is in here, give me these rows in
bounded batches, and prove you cannot write. The third one is not a claim: every
connector runs real write statements against its own connection at start-up and
records the engine's refusal.

SQLite is opened read-only by the engine itself. The four server engines
(PostgreSQL, MySQL, SQL Server, Oracle) are registered by
:mod:`omni.connectors.engines`, whose drivers are imported only when a connection
is actually opened, so this package imports on a machine that has none of them.
"""

from omni.connectors import engines as _engines  # noqa: F401 - registers the server connectors
from omni.connectors.base import (
    ColumnInfo,
    Connector,
    ConnectorError,
    ReadOnlyProof,
    TableInfo,
    WriteAttempt,
)
from omni.connectors.dbapi import (
    DbapiConnector,
    DecimalPrecisionError,
    DriverUnavailableError,
    LogicalKind,
    LogicalType,
    ValueCoercionError,
)
from omni.connectors.drift import (
    DriftChange,
    DriftReport,
    TableContract,
    compare_contract,
    header_drift,
    load_contract,
    save_contract,
)
from omni.connectors.engines import (
    DIALECTS,
    SERVER_ENGINES,
    ConnectionTest,
    DriverStatus,
    check_connection,
    create_connector,
    driver_status,
)
from omni.connectors.erp import (
    DEFAULT_EXPORT_BATCH,
    ERP_ADAPTERS,
    ErpProfile,
    ExportBatch,
    get_adapter,
    iter_export,
    load_profile,
    profile_from_json,
    read_export,
    register_adapter,
)
from omni.connectors.licensing import (
    ConnectorNotLicensedError,
    DatabaseImportGuard,
    current_guard,
    guard_from_environment,
    install_guard,
    reset_guard,
    using_guard,
)
from omni.connectors.profiles import (
    DEFAULT_PORTS,
    ENGINE_LABELS_AR,
    PROFILE_FIELDS,
    ConnectionProfile,
    Engine,
    profile_from_url,
)
from omni.connectors.provenance_ref import (
    ProvenanceTap,
    batch_provenance,
    database_source,
    file_source,
    verify_source,
)
from omni.connectors.secrets import SecretStore, SecretStoreError
from omni.connectors.sql import SqliteConnector

__all__ = [
    "DEFAULT_EXPORT_BATCH",
    "DEFAULT_PORTS",
    "DIALECTS",
    "ENGINE_LABELS_AR",
    "ERP_ADAPTERS",
    "PROFILE_FIELDS",
    "SERVER_ENGINES",
    "ColumnInfo",
    "ConnectionProfile",
    "ConnectionTest",
    "Connector",
    "ConnectorError",
    "ConnectorNotLicensedError",
    "DatabaseImportGuard",
    "DbapiConnector",
    "DecimalPrecisionError",
    "DriftChange",
    "DriftReport",
    "DriverStatus",
    "DriverUnavailableError",
    "Engine",
    "ErpProfile",
    "ExportBatch",
    "LogicalKind",
    "LogicalType",
    "ProvenanceTap",
    "ReadOnlyProof",
    "SecretStore",
    "SecretStoreError",
    "SqliteConnector",
    "TableContract",
    "TableInfo",
    "ValueCoercionError",
    "WriteAttempt",
    "batch_provenance",
    "check_connection",
    "compare_contract",
    "create_connector",
    "current_guard",
    "database_source",
    "driver_status",
    "file_source",
    "get_adapter",
    "guard_from_environment",
    "header_drift",
    "install_guard",
    "iter_export",
    "load_contract",
    "load_profile",
    "profile_from_json",
    "profile_from_url",
    "read_export",
    "register_adapter",
    "reset_guard",
    "save_contract",
    "using_guard",
    "verify_source",
]
