"""Metadata catalog on SQLite.

SQLite is the catalog engine, not DuckDB, and the reason is failure behaviour:
the catalog is small, highly transactional, written on every commit, and must
survive a crash mid-write on a laptop. SQLite in WAL mode gives ACID commits,
single-file portability and a zero-install dependency on Windows. What that
costs: no columnar scans or analytical joins over metadata at scale, which the
engine does not need (DuckDB still owns analytical queries over data files).

Every write goes through :meth:`Catalog.transaction`, so a caller cannot leave
the catalog half-updated.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniError

SCHEMA_VERSION: Final[int] = 1

SCHEMA_SQL: Final[str] = """
CREATE TABLE IF NOT EXISTS schema_info (
  version INTEGER NOT NULL,
  applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS objects (
  key TEXT PRIMARY KEY,
  size INTEGER NOT NULL,
  stored_size INTEGER NOT NULL,
  media_type TEXT NOT NULL,
  compression TEXT NOT NULL,
  encrypted INTEGER NOT NULL,
  key_id TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS datasets (
  dataset_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL,
  current_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS dataset_versions (
  dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  content_hash TEXT NOT NULL,
  object_key TEXT NOT NULL,
  rows INTEGER NOT NULL,
  columns_json TEXT NOT NULL,
  parent_version INTEGER,
  operation_id TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (dataset_id, version)
);
CREATE TABLE IF NOT EXISTS operations (
  op_id TEXT PRIMARY KEY,
  dataset_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  step TEXT NOT NULL,
  params_json TEXT NOT NULL,
  input_hash TEXT NOT NULL,
  output_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cache_entries (
  cache_key TEXT PRIMARY KEY,
  source_hash TEXT NOT NULL,
  parser_id TEXT NOT NULL,
  object_key TEXT NOT NULL,
  size INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  last_used_at TEXT NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0,
  meta_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_cache_source ON cache_entries(source_hash);
CREATE INDEX IF NOT EXISTS idx_versions_dataset ON dataset_versions(dataset_id);
"""


class CatalogError(OmniError):
    """Raised when the catalog is unreadable, corrupt or misused."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-040", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def utc_now() -> str:
    """ISO-8601 UTC timestamp used for every catalog row."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class VersionRow:
    """One row of ``dataset_versions``."""

    dataset_id: str
    version: int
    content_hash: str
    object_key: str
    rows: int
    columns: tuple[dict[str, Any], ...]
    parent_version: int | None
    operation_id: str | None
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the CLI and the report."""
        return {
            "dataset_id": self.dataset_id,
            "version": self.version,
            "content_hash": self.content_hash,
            "object_key": self.object_key,
            "rows": self.rows,
            "columns": list(self.columns),
            "parent_version": self.parent_version,
            "operation_id": self.operation_id,
            "created_at": self.created_at,
        }


class Catalog:
    """SQLite-backed metadata catalog."""

    def __init__(self, path: Path) -> None:
        """Open (or create) the catalog at ``path``."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._initialise()

    def _initialise(self) -> None:
        # ``executescript`` commits any open transaction, so the DDL runs in
        # autocommit mode and only the version row is written transactionally.
        self._conn.executescript(SCHEMA_SQL)
        with self.transaction() as conn:
            row = conn.execute("SELECT version FROM schema_info").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO schema_info(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now()),
                )
            elif int(row["version"]) != SCHEMA_VERSION:
                raise CatalogError(
                    "catalog schema version mismatch",
                    code="OMNI-STORE-041",
                    context={"found": int(row["version"]), "expected": SCHEMA_VERSION},
                )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block in one SQLite transaction, rolling back on any error."""
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    def close(self) -> None:
        """Close the connection."""
        self._conn.close()

    # ---- objects ------------------------------------------------------
    def register_object(
        self,
        key: str,
        *,
        size: int,
        stored_size: int,
        media_type: str,
        compression: str,
        encrypted: bool,
        key_id: str | None,
    ) -> None:
        """Record an object in the catalog (idempotent)."""
        with self.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO objects(key,size,stored_size,media_type,compression,"
                "encrypted,key_id,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    key,
                    size,
                    stored_size,
                    media_type,
                    compression,
                    int(encrypted),
                    key_id,
                    utc_now(),
                ),
            )

    def object_row(self, key: str) -> dict[str, Any] | None:
        """Return the catalog row for an object, if present."""
        row = self._conn.execute("SELECT * FROM objects WHERE key = ?", (key,)).fetchone()
        return dict(row) if row is not None else None

    def referenced_objects(self) -> set[str]:
        """Every object key still referenced by a version, operation or cache entry."""
        keys: set[str] = set()
        for sql in (
            "SELECT object_key FROM dataset_versions",
            "SELECT object_key FROM cache_entries",
        ):
            for row in self._conn.execute(sql):
                keys.add(str(row[0]))
        return keys

    # ---- datasets and versions ---------------------------------------
    def create_dataset(self, dataset_id: str, name: str, *, created_by: str = "engine") -> None:
        """Register a dataset identity."""
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO datasets(dataset_id,name,created_at,created_by,current_version)"
                " VALUES (?,?,?,?,0)",
                (dataset_id, name, utc_now(), created_by),
            )

    def dataset_row(self, dataset_id: str) -> dict[str, Any] | None:
        """Return the dataset row, if present."""
        row = self._conn.execute(
            "SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)
        ).fetchone()
        return dict(row) if row is not None else None

    def all_versions(self) -> list[VersionRow]:
        """كل صفوف النسخ في كل البيانات، الأقدم الأول."""
        rows = self._conn.execute(
            "SELECT * FROM dataset_versions ORDER BY dataset_id, version"
        ).fetchall()
        return [self._version(row) for row in rows]

    def set_content_hash(self, dataset_id: str, version: int, content_hash: str) -> bool:
        """صحّح هاش صف نسخة قائم، وأرجع هل الصف كان موجودًا."""
        with self.transaction() as conn:
            cursor = conn.execute(
                "UPDATE dataset_versions SET content_hash = ? WHERE dataset_id = ? AND version = ?",
                (content_hash, dataset_id, version),
            )
            return bool(cursor.rowcount)

    def add_version(
        self,
        dataset_id: str,
        *,
        content_hash: str,
        object_key: str,
        rows: int,
        columns: tuple[dict[str, Any], ...],
        parent_version: int | None = None,
        operation_id: str | None = None,
    ) -> int:
        """Append a version atomically and return its number."""
        with self.transaction() as conn:
            current = conn.execute(
                "SELECT current_version FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
            if current is None:
                raise CatalogError(
                    "dataset is not registered",
                    code="OMNI-STORE-042",
                    context={"dataset_id": dataset_id},
                )
            version = int(current["current_version"]) + 1
            conn.execute(
                "INSERT INTO dataset_versions(dataset_id,version,content_hash,object_key,rows,"
                "columns_json,parent_version,operation_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    dataset_id,
                    version,
                    content_hash,
                    object_key,
                    rows,
                    json.dumps(columns, ensure_ascii=False),
                    parent_version,
                    operation_id,
                    utc_now(),
                ),
            )
            conn.execute(
                "UPDATE datasets SET current_version = ? WHERE dataset_id = ?",
                (version, dataset_id),
            )
        return version

    def latest_version(self, dataset_id: str) -> VersionRow | None:
        """The newest version of a dataset, if any."""
        row = self._conn.execute(
            "SELECT * FROM dataset_versions WHERE dataset_id = ? ORDER BY version DESC LIMIT 1",
            (dataset_id,),
        ).fetchone()
        return self._version(row) if row is not None else None

    def version(self, dataset_id: str, version: int) -> VersionRow | None:
        """One specific version."""
        row = self._conn.execute(
            "SELECT * FROM dataset_versions WHERE dataset_id = ? AND version = ?",
            (dataset_id, version),
        ).fetchone()
        return self._version(row) if row is not None else None

    def history(self, dataset_id: str) -> list[VersionRow]:
        """Every version of a dataset, oldest first."""
        rows = self._conn.execute(
            "SELECT * FROM dataset_versions WHERE dataset_id = ? ORDER BY version",
            (dataset_id,),
        ).fetchall()
        return [self._version(row) for row in rows]

    @staticmethod
    def _version(row: sqlite3.Row) -> VersionRow:
        return VersionRow(
            dataset_id=str(row["dataset_id"]),
            version=int(row["version"]),
            content_hash=str(row["content_hash"]),
            object_key=str(row["object_key"]),
            rows=int(row["rows"]),
            columns=tuple(json.loads(row["columns_json"])),
            parent_version=(
                int(row["parent_version"]) if row["parent_version"] is not None else None
            ),
            operation_id=(str(row["operation_id"]) if row["operation_id"] is not None else None),
            created_at=str(row["created_at"]),
        )

    def record_operation(
        self,
        op_id: str,
        *,
        dataset_id: str,
        version: int,
        step: str,
        params: dict[str, Any],
        input_hash: str,
        output_hash: str,
    ) -> None:
        """Record one executed operation."""
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO operations(op_id,dataset_id,version,step,params_json,input_hash,"
                "output_hash,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    op_id,
                    dataset_id,
                    version,
                    step,
                    json.dumps(params, ensure_ascii=False, sort_keys=True),
                    input_hash,
                    output_hash,
                    utc_now(),
                ),
            )

    def operations(self, dataset_id: str) -> list[dict[str, Any]]:
        """Every recorded operation for a dataset, oldest first."""
        rows = self._conn.execute(
            "SELECT * FROM operations WHERE dataset_id = ? ORDER BY rowid", (dataset_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    # ---- health -------------------------------------------------------
    def integrity_check(self) -> str:
        """Run SQLite's own integrity check; returns its verdict string."""
        row = self._conn.execute("PRAGMA integrity_check").fetchone()
        return str(row[0])

    def checkpoint(self) -> None:
        """Fold the WAL back into the main database file."""
        self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def stats(self) -> dict[str, int]:
        """Row counts for the report."""
        counts: dict[str, int] = {}
        for table in ("objects", "datasets", "dataset_versions", "operations", "cache_entries"):
            row = self._conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 - fixed names
            counts[table] = int(row[0])
        return counts
