"""Parsed-result cache with explicit invalidation.

A cache entry is keyed by *everything* that can change the result: the source
content hash, the parser identity and version, the parser options, and the
engine version. Change any of them and the key changes, so a stale entry can
never be served by accident. On top of that the cache supports explicit
invalidation by key or by source, a TTL, and LRU eviction when it grows past its
entry or byte budget.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import pyarrow as pa
from pyarrow import ipc

from omni.core.exceptions import OmniError
from omni.core.ids import canonical_json, sha256_hex
from omni.storage.catalog import Catalog, utc_now
from omni.storage.schema import require_unique_columns
from omni.storage.store import ContentAddressedStore

DEFAULT_TTL_SECONDS: Final[int] = 7 * 24 * 3600
DEFAULT_MAX_ENTRIES: Final[int] = 10_000


class CacheError(OmniError):
    """Raised when a cache entry cannot be read or is inconsistent."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-050", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def table_to_ipc(table: pa.Table) -> bytes:
    """Serialise an Arrow table to an IPC file in memory."""
    sink = pa.BufferOutputStream()
    with ipc.new_file(sink, table.schema) as writer:
        writer.write_table(table)
    return bytes(sink.getvalue().to_pybytes())


def ipc_to_table(payload: bytes) -> pa.Table:
    """Read an Arrow IPC file from memory."""
    try:
        return ipc.open_file(pa.BufferReader(payload)).read_all()
    except pa.ArrowException as exc:
        raise CacheError(
            "cached payload is not a readable Arrow IPC file",
            code="OMNI-STORE-051",
            context={"bytes": len(payload)},
        ) from exc


@dataclass(frozen=True, slots=True)
class ParseKey:
    """Everything that determines a parse result."""

    source_hash: str
    parser_id: str
    parser_version: str
    engine_version: str
    options: tuple[tuple[str, str], ...] = ()

    @classmethod
    def build(
        cls,
        *,
        source_hash: str,
        parser_id: str,
        parser_version: str,
        engine_version: str,
        options: Mapping[str, Any] | None = None,
    ) -> ParseKey:
        """Build a key from a plain options mapping."""
        pairs = tuple(sorted((str(k), str(v)) for k, v in (options or {}).items()))
        return cls(
            source_hash=source_hash,
            parser_id=parser_id,
            parser_version=parser_version,
            engine_version=engine_version,
            options=pairs,
        )

    def digest(self) -> str:
        """Stable cache key: SHA-256 over the canonical form."""
        return sha256_hex(
            canonical_json(
                {
                    "source_hash": self.source_hash,
                    "parser_id": self.parser_id,
                    "parser_version": self.parser_version,
                    "engine_version": self.engine_version,
                    "options": dict(self.options),
                }
            )
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise for logs and reports."""
        return {
            "source_hash": self.source_hash,
            "parser_id": self.parser_id,
            "parser_version": self.parser_version,
            "engine_version": self.engine_version,
            "options": dict(self.options),
        }


@dataclass(slots=True)
class CacheStats:
    """Counters and size of the cache."""

    entries: int
    bytes: int
    hits: int
    misses: int
    evictions: int
    expirations: int

    def to_dict(self) -> dict[str, int]:
        """Serialise for the report."""
        return {
            "entries": self.entries,
            "bytes": self.bytes,
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "expirations": self.expirations,
        }


class ParsedResultCache:
    """Cache of parsed results, stored as content-addressed objects."""

    def __init__(
        self,
        catalog: Catalog,
        store: ContentAddressedStore,
        *,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        max_bytes: int = 512 * 1024 * 1024,
    ) -> None:
        """Bind the cache to a catalog and a store."""
        self.catalog = catalog
        self.store = store
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.expirations = 0

    # ---- read ---------------------------------------------------------
    def get_bytes(self, key: ParseKey) -> bytes | None:
        """Return cached bytes, or ``None`` on miss/expiry."""
        digest = key.digest()
        row = self.catalog._conn.execute(
            "SELECT * FROM cache_entries WHERE cache_key = ?", (digest,)
        ).fetchone()
        if row is None:
            self.misses += 1
            return None
        if self._expired(str(row["created_at"])):
            self.invalidate(key)
            self.expirations += 1
            self.misses += 1
            return None
        try:
            payload = self.store.get_bytes(str(row["object_key"]))
        except OmniError:
            # The object vanished or is corrupt: drop the entry, never serve it.
            self.invalidate(key)
            self.misses += 1
            return None
        with self.catalog.transaction() as conn:
            conn.execute(
                "UPDATE cache_entries SET hits = hits + 1, last_used_at = ? WHERE cache_key = ?",
                (utc_now(), digest),
            )
        self.hits += 1
        return payload

    def get_table(self, key: ParseKey) -> pa.Table | None:
        """Return a cached Arrow table, or ``None``."""
        payload = self.get_bytes(key)
        return ipc_to_table(payload) if payload is not None else None

    # ---- write --------------------------------------------------------
    def put_bytes(
        self, key: ParseKey, payload: bytes, *, meta: Mapping[str, Any] | None = None
    ) -> str:
        """Store bytes under ``key``; returns the object key."""
        entry = self.store.put_bytes(payload, media_type="application/vnd.apache.arrow.file")
        digest = key.digest()
        now = utc_now()
        with self.catalog.transaction() as conn:
            conn.execute(
                "INSERT INTO cache_entries(cache_key,source_hash,parser_id,object_key,size,"
                "created_at,last_used_at,hits,meta_json) VALUES (?,?,?,?,?,?,?,0,?)"
                " ON CONFLICT(cache_key) DO UPDATE SET object_key=excluded.object_key,"
                " size=excluded.size, created_at=excluded.created_at,"
                " last_used_at=excluded.last_used_at, meta_json=excluded.meta_json",
                (
                    digest,
                    key.source_hash,
                    key.parser_id,
                    entry.key,
                    entry.size,
                    now,
                    now,
                    json.dumps(dict(meta or {}), ensure_ascii=False, sort_keys=True),
                ),
            )
        self.catalog.register_object(
            entry.key,
            size=entry.size,
            stored_size=entry.stored_size,
            media_type=entry.media_type,
            compression=entry.compression,
            encrypted=entry.encrypted,
            key_id=entry.key_id,
        )
        self.evict_if_needed()
        return entry.key

    def put_table(
        self, key: ParseKey, table: pa.Table, *, meta: Mapping[str, Any] | None = None
    ) -> str:
        """Store an Arrow table under ``key``."""
        require_unique_columns(table, where="a cached table")
        return self.put_bytes(key, table_to_ipc(table), meta=meta)

    # ---- invalidation -------------------------------------------------
    def invalidate(self, key: ParseKey) -> bool:
        """Drop one entry; ``True`` when something was removed."""
        with self.catalog.transaction() as conn:
            cursor = conn.execute("DELETE FROM cache_entries WHERE cache_key = ?", (key.digest(),))
        return cursor.rowcount > 0

    def invalidate_source(self, source_hash: str) -> int:
        """Drop every entry derived from a source hash."""
        with self.catalog.transaction() as conn:
            cursor = conn.execute("DELETE FROM cache_entries WHERE source_hash = ?", (source_hash,))
        return int(cursor.rowcount)

    def purge_expired(self) -> int:
        """Drop every expired entry; returns how many were removed."""
        rows = self.catalog._conn.execute(
            "SELECT cache_key, created_at FROM cache_entries"
        ).fetchall()
        stale = [str(row["cache_key"]) for row in rows if self._expired(str(row["created_at"]))]
        if stale:
            with self.catalog.transaction() as conn:
                conn.executemany(
                    "DELETE FROM cache_entries WHERE cache_key = ?", [(key,) for key in stale]
                )
        self.expirations += len(stale)
        return len(stale)

    def evict_if_needed(self) -> int:
        """Evict least-recently-used entries until the cache is inside its limits."""
        stats = self.stats()
        removed = 0
        while stats.entries > self.max_entries or stats.bytes > self.max_bytes:
            row = self.catalog._conn.execute(
                "SELECT cache_key, size FROM cache_entries ORDER BY last_used_at LIMIT 1"
            ).fetchone()
            if row is None:
                break
            with self.catalog.transaction() as conn:
                conn.execute(
                    "DELETE FROM cache_entries WHERE cache_key = ?", (str(row["cache_key"]),)
                )
            removed += 1
            stats = self.stats()
        self.evictions += removed
        return removed

    def _expired(self, created_at: str) -> bool:
        if self.ttl_seconds <= 0:
            return False
        created = datetime.fromisoformat(created_at)
        return datetime.now(UTC) - created > timedelta(seconds=self.ttl_seconds)

    def stats(self) -> CacheStats:
        """Current entries, bytes and counters."""
        row = self.catalog._conn.execute(
            "SELECT count(*), coalesce(sum(size),0) FROM cache_entries"
        ).fetchone()
        return CacheStats(
            entries=int(row[0]),
            bytes=int(row[1]),
            hits=self.hits,
            misses=self.misses,
            evictions=self.evictions,
            expirations=self.expirations,
        )
