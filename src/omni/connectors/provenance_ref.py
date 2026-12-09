"""Provenance for a connector read: which source, which batch, how exact.

Guarantee 1 of the specification is that every value traces back to its source,
and a database row or an ERP export line is a source in exactly the sense a cell
or a page is. A connector that hands back a ``pyarrow.RecordBatch`` and nothing
else breaks that guarantee at the first layer, so this module builds the same
:class:`omni.provenance.models.Provenance` record the file readers build.

Three pieces:

* :func:`file_source` fingerprints a file with SHA-256 and leaves it
  ``unverified``; :func:`verify_source` re-hashes it after the read and returns a
  ``verified`` copy, or refuses by name. Source immutability is therefore measured
  rather than asserted (guarantee 2).
* :func:`database_source` describes a server by engine, host, database and the
  schema that was read. The digest covers that descriptor, so a table that gains
  or loses a column changes the source identity instead of silently reusing the
  old one. A live server cannot be re-hashed, so its integrity is reported as
  ``not_applicable`` rather than pretending to be verified.
* :func:`batch_provenance` builds one record per batch, naming the batch index,
  the first row and the query digest. :class:`ProvenanceTap` wraps any connector
  and yields ``(batch, provenance)`` pairs, so rows cannot be taken without the
  record that says where they came from.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa

from omni import ENGINE_VERSION
from omni.connectors.base import Connector, ConnectorError, TableInfo
from omni.core.ids import canonical_json, sha256_file, sha256_hex, stable_id
from omni.provenance.models import (
    Actor,
    ActorKind,
    Confidence,
    ConfidenceBasis,
    IntegrityStatus,
    LineLocation,
    Location,
    Method,
    MethodRecord,
    Provenance,
    SourceKind,
    SourceRef,
    WholeSourceLocation,
)

#: Stamped into every record so a report can name the component that read.
TOOL: str = "omni.connectors"

#: The batch size used when a caller does not choose one.
DEFAULT_TAP_BATCH_SIZE: int = 50_000


def _now() -> datetime:
    """Return the current instant, timezone-aware."""
    return datetime.now(UTC)


def file_source(
    path: str | Path,
    *,
    source_id: str = "",
    kind: SourceKind = SourceKind.FILE,
    captured_at: datetime | None = None,
) -> SourceRef:
    """Fingerprint a file and describe it as a source, without claiming verification.

    The record comes back ``unverified`` on purpose: at this point the bytes have
    been hashed, not re-read. Call :func:`verify_source` after the read to promote
    it, which is what makes the immutability claim a measurement.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise ConnectorError(
            "the source file does not exist",
            code="OMNI-CON-063",
            context={"path": str(file_path)},
        )
    digest = sha256_file(file_path)
    return SourceRef(
        source_id=source_id
        or stable_id(
            "source_file",
            {"path": str(file_path.resolve()), "sha256": digest.sha256},
        ),
        kind=kind,
        uri=file_path.resolve().as_uri(),
        sha256=digest.sha256,
        size_bytes=digest.size_bytes,
        captured_at=captured_at or _now(),
        integrity=IntegrityStatus.UNVERIFIED,
    )


def verify_source(
    source: SourceRef, path: str | Path, *, verified_at: datetime | None = None
) -> SourceRef:
    """Re-hash the file after the read and return a ``verified`` copy, or refuse.

    A source that changed between the fingerprint and this call is reported with
    both digests and both sizes, because "hash mismatch" alone hides whether the
    file was truncated or rewritten.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise ConnectorError(
            "the source file disappeared during the read",
            code="OMNI-CON-063",
            context={"path": str(file_path)},
        )
    digest = sha256_file(file_path)
    if digest.sha256 != source.sha256 or digest.size_bytes != source.size_bytes:
        raise ConnectorError(
            "the source changed after it was read",
            code="OMNI-CON-064",
            context={
                "path": str(file_path),
                "expected_sha256": source.sha256,
                "found_sha256": digest.sha256,
                "expected_size_bytes": source.size_bytes,
                "found_size_bytes": digest.size_bytes,
            },
        )
    return source.model_copy(
        update={
            "integrity": IntegrityStatus.VERIFIED,
            "integrity_verified_at": verified_at or _now(),
        }
    )


@dataclass(frozen=True, slots=True)
class DatabaseIdentity:
    """What makes one server-side source different from another.

    The password is not a field here and cannot become one: identity is engine,
    host, database and server version, all of which are safe to print.
    """

    engine: str
    host: str = ""
    database: str = ""
    server_version: str = ""

    def locator(self) -> str:
        """A credential-free URI for the record and for the report."""
        return f"db://{self.engine}/{self.host or '-'}/{self.database or '-'}"

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the digest and for the report."""
        return {
            "engine": self.engine,
            "host": self.host,
            "database": self.database,
            "server_version": self.server_version,
        }


def database_source(
    identity: DatabaseIdentity,
    *,
    tables: Sequence[TableInfo] = (),
    source_id: str = "",
    captured_at: datetime | None = None,
) -> SourceRef:
    """Describe a server source; the digest covers the identity and the schema read.

    ``size_bytes`` is zero because a live server has no byte size, and the
    integrity is ``not_applicable`` because there are no bytes to re-hash. The
    descriptor digest is what makes drift visible: a column added to a table the
    read touched changes the digest.
    """
    payload: dict[str, Any] = {
        "identity": identity.to_dict(),
        "tables": [
            {
                "name": table.name,
                "schema": table.schema,
                "columns": [
                    {"name": column.name, "type": column.type_name, "nullable": column.nullable}
                    for column in table.columns
                ],
            }
            for table in tables
        ],
    }
    digest = sha256_hex(canonical_json(payload))
    return SourceRef(
        source_id=source_id or stable_id("source_database", payload),
        kind=SourceKind.DATABASE,
        uri=identity.locator(),
        sha256=digest,
        size_bytes=0,
        captured_at=captured_at or _now(),
        integrity=IntegrityStatus.NOT_APPLICABLE,
    )


def batch_provenance(
    source: SourceRef,
    *,
    batch_index: int,
    rows: int,
    first_row: int = 0,
    query: str = "",
    location: Location | None = None,
    created_at: datetime | None = None,
    notes: str | None = None,
) -> Provenance:
    """Build the provenance record of one batch read from ``source``.

    A file batch points at the line the batch starts on, because an export has
    lines; a server batch points at the source as a whole and carries the row
    range in the method parameters, because a query result has no stable row
    address to name.
    """
    if batch_index < 0:
        raise ConnectorError(
            "a batch index cannot be negative",
            code="OMNI-CON-065",
            context={"batch_index": batch_index},
        )
    if rows < 0 or first_row < 0:
        raise ConnectorError(
            "a row count and a row offset cannot be negative",
            code="OMNI-CON-065",
            context={"rows": rows, "first_row": first_row},
        )
    payload = {
        "source": source.source_id,
        "sha256": source.sha256,
        "batch": batch_index,
        "first_row": first_row,
        "rows": rows,
    }
    parameters = {
        "batch_index": str(batch_index),
        "first_row": str(first_row),
        "rows": str(rows),
    }
    if query:
        parameters["query_sha256"] = sha256_hex(query.encode("utf-8"))
    where = location
    if where is None:
        where = (
            LineLocation(line=first_row + 1)
            if source.kind is SourceKind.FILE
            else WholeSourceLocation()
        )
    return Provenance(
        value_id=stable_id("connector_batch", payload),
        sources=[source],
        location=where,
        method=MethodRecord(
            name=Method.DIRECT_READ,
            tool=TOOL,
            tool_version=ENGINE_VERSION,
            parameters=parameters,
        ),
        confidence=Confidence(
            score=1.0,
            basis=ConfidenceBasis.EXACT,
            signals={},
            review_required=False,
        ),
        lineage_node_id=stable_id("connector_read", payload),
        actor=Actor(kind=ActorKind.IMPORTER, actor_id=TOOL),
        created_at=created_at or _now(),
        notes=notes,
    )


@dataclass(slots=True)
class ProvenanceTap:
    """A connector read that cannot hand out rows without their provenance."""

    connector: Connector
    source: SourceRef
    table: str = ""

    def batches(
        self, query: str, *, batch_size: int = DEFAULT_TAP_BATCH_SIZE
    ) -> Iterator[tuple[pa.RecordBatch, Provenance]]:
        """Yield ``(batch, provenance)`` pairs with cumulative row offsets."""
        if batch_size < 1:
            raise ConnectorError(
                "a batch size must be at least one row",
                code="OMNI-CON-065",
                context={"batch_size": batch_size},
            )
        first_row = 0
        for index, batch in enumerate(self.connector.batches(query, batch_size=batch_size)):
            rows = batch.num_rows
            record = batch_provenance(
                self.source,
                batch_index=index,
                rows=rows,
                first_row=first_row,
                query=query,
            )
            yield batch, record
            first_row += rows
