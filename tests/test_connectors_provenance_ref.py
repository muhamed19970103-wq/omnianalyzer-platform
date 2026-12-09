"""Provenance for a connector read: the source, the batch, the query digest."""

from __future__ import annotations

import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus_sql import build_database
from omni.connectors import ConnectorError, SqliteConnector
from omni.connectors.base import ColumnInfo, TableInfo
from omni.connectors.provenance_ref import (
    DatabaseIdentity,
    ProvenanceTap,
    batch_provenance,
    database_source,
    file_source,
    verify_source,
)
from omni.provenance.models import (
    IntegrityStatus,
    LineLocation,
    SourceKind,
    WholeSourceLocation,
)


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A generated database with a known row count."""
    path = tmp_path_factory.mktemp("provenance") / "small.sqlite"
    build_database(path, rows=600, batch=200)
    return path


class TestFileSource:
    """A file is fingerprinted before the read and verified after it."""

    def test_the_digest_is_the_file_s_sha256(self, tmp_path: Path) -> None:
        """The record carries the digest the file actually has."""
        path = tmp_path / "export.csv"
        path.write_text("a;b\n1;2\n", encoding="utf-8")
        source = file_source(path)
        assert source.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
        assert source.size_bytes == path.stat().st_size
        assert source.uri.startswith("file://")
        assert source.kind is SourceKind.FILE

    def test_a_fresh_record_is_not_verified(self, tmp_path: Path) -> None:
        """Hashing before the read is not the same as re-checking after it."""
        path = tmp_path / "export.csv"
        path.write_text("a;b\n", encoding="utf-8")
        assert file_source(path).integrity is IntegrityStatus.UNVERIFIED

    def test_verification_promotes_the_record(self, tmp_path: Path) -> None:
        """An unchanged file becomes verified, with the instant it was checked."""
        path = tmp_path / "export.csv"
        path.write_text("a;b\n1;2\n", encoding="utf-8")
        verified = verify_source(file_source(path), path)
        assert verified.integrity is IntegrityStatus.VERIFIED
        assert verified.integrity_verified_at is not None
        assert verified.sha256 == file_source(path).sha256

    def test_a_changed_source_is_refused_with_both_digests(self, tmp_path: Path) -> None:
        """A file rewritten during the read is named, not silently accepted."""
        path = tmp_path / "export.csv"
        path.write_text("a;b\n1;2\n", encoding="utf-8")
        source = file_source(path)
        path.write_text("a;b\n1;3\n", encoding="utf-8")
        with pytest.raises(ConnectorError) as caught:
            verify_source(source, path)
        assert caught.value.code == "OMNI-CON-064"
        assert caught.value.context["expected_sha256"] == source.sha256
        assert caught.value.context["found_sha256"] != source.sha256

    def test_a_missing_file_is_reported(self, tmp_path: Path) -> None:
        """A path that is not a file is refused by name."""
        with pytest.raises(ConnectorError) as caught:
            file_source(tmp_path / "absent.csv")
        assert caught.value.code == "OMNI-CON-063"


class TestDatabaseSource:
    """A server source is described by identity and by the schema that was read."""

    def test_the_digest_is_stable_for_one_identity(self, database: Path) -> None:
        """Two reads of the same server and schema produce one identity."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        with SqliteConnector(database) as connector:
            tables = connector.tables()
        first = database_source(identity, tables=tables)
        second = database_source(identity, tables=tables)
        assert first.sha256 == second.sha256
        assert first.source_id == second.source_id
        assert first.uri == f"db://sqlite/-/{database}"

    def test_a_new_column_changes_the_identity(self, database: Path) -> None:
        """Drift is visible in the source digest, not hidden behind a stable id."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        table = TableInfo(
            name="transactions",
            columns=(ColumnInfo(name="id", type_name="INTEGER"),),
            row_count=1,
        )
        before = database_source(identity, tables=(table,))
        wider = TableInfo(
            name="transactions",
            columns=(
                ColumnInfo(name="id", type_name="INTEGER"),
                ColumnInfo(name="memo", type_name="TEXT"),
            ),
            row_count=1,
        )
        after = database_source(identity, tables=(wider,))
        assert before.sha256 != after.sha256

    def test_the_locator_carries_no_credential(self) -> None:
        """Identity is engine, host and database; a password has no field to hide in."""
        identity = DatabaseIdentity(
            engine="postgres", host="ledger.internal", database="books", server_version="16.2"
        )
        assert identity.locator() == "db://postgres/ledger.internal/books"
        assert "@" not in identity.locator()
        assert "secret" not in identity.to_dict()

    def test_a_live_server_reports_no_integrity_claim(self, database: Path) -> None:
        """A server has no bytes to re-hash, so the record does not claim any."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        assert database_source(identity).integrity is IntegrityStatus.NOT_APPLICABLE


class TestBatchProvenance:
    """One record per batch, naming the batch, the row range and the query."""

    def test_a_file_batch_points_at_its_first_line(self, tmp_path: Path) -> None:
        """An export has lines, so the batch says which line it starts on."""
        path = tmp_path / "export.csv"
        path.write_text("a;b\n1;2\n", encoding="utf-8")
        source = file_source(path)
        record = batch_provenance(source, batch_index=2, rows=500, first_row=1000, query="")
        assert isinstance(record.location, LineLocation)
        assert record.location.line == 1001
        assert record.method.parameters["first_row"] == "1000"
        assert record.method.parameters["rows"] == "500"
        assert record.confidence.score == 1.0
        assert record.sources[0].sha256 == source.sha256

    def test_a_server_batch_points_at_the_source_and_names_the_query(self, database: Path) -> None:
        """A query result has no stable row address, so the digest travels instead."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        source = database_source(identity)
        record = batch_provenance(source, batch_index=0, rows=10, query="SELECT * FROM t")
        assert isinstance(record.location, WholeSourceLocation)
        assert "query_sha256" in record.method.parameters

    def test_the_same_batch_produces_the_same_record(self, database: Path) -> None:
        """A record is content-addressed, so a replay of one batch hashes the same."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        source = database_source(identity)
        created = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
        first = batch_provenance(source, batch_index=1, rows=5, first_row=5, created_at=created)
        second = batch_provenance(source, batch_index=1, rows=5, first_row=5, created_at=created)
        assert first.value_id == second.value_id
        assert first.content_hash == second.content_hash

    def test_a_negative_index_is_refused(self, database: Path) -> None:
        """Arguments that cannot describe a batch are refused, not coerced."""
        source = database_source(DatabaseIdentity(engine="sqlite", database=str(database)))
        with pytest.raises(ConnectorError) as caught:
            batch_provenance(source, batch_index=-1, rows=1)
        assert caught.value.code == "OMNI-CON-065"


class TestProvenanceTap:
    """A read through the tap cannot produce rows without their provenance."""

    def test_every_batch_arrives_with_its_record(self, database: Path) -> None:
        """Three batches produce three records with cumulative offsets."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        with SqliteConnector(database) as connector:
            tap = ProvenanceTap(connector, database_source(identity, tables=connector.tables()))
            pairs = list(tap.batches("SELECT * FROM transactions", batch_size=200))
        assert len(pairs) == 3
        assert [record.method.parameters["first_row"] for _, record in pairs] == [
            "0",
            "200",
            "400",
        ]
        assert [batch.num_rows for batch, _ in pairs] == [200, 200, 200]
        assert sum(batch.num_rows for batch, _ in pairs) == 600

    def test_the_records_are_distinct_and_traceable(self, database: Path) -> None:
        """Each batch names itself, and every record carries the one source."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        with SqliteConnector(database) as connector:
            source = database_source(identity, tables=connector.tables())
            records = [
                record
                for _, record in ProvenanceTap(connector, source).batches(
                    "SELECT * FROM transactions", batch_size=300
                )
            ]
        assert len({record.value_id for record in records}) == 2
        assert {record.sources[0].source_id for record in records} == {source.source_id}

    def test_a_zero_batch_size_is_refused(self, database: Path) -> None:
        """A batch of zero rows would loop forever, so it is refused up front."""
        identity = DatabaseIdentity(engine="sqlite", database=str(database))
        with SqliteConnector(database) as connector:
            tap = ProvenanceTap(connector, database_source(identity))
            with pytest.raises(ConnectorError) as caught:
                list(tap.batches("SELECT * FROM transactions", batch_size=0))
        assert caught.value.code == "OMNI-CON-065"
