"""Tests for the Parquet and Avro readers."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import fastavro
import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_tabular
from omni.readers.ooxml import ReaderError
from omni.readers.tabular import (
    avro_schema,
    compare,
    iter_parquet,
    parquet_row_count,
    parquet_schema,
    read_avro,
    read_parquet,
)


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Corpus."""
    return corpus_tabular.build(tmp_path_factory.mktemp("tabular"))


class TestParquet:
    """TestParquet."""

    def test_schema(self, corpus: dict[str, Path]) -> None:
        """Schema."""
        schema = parquet_schema(corpus["parquet"])
        assert schema.names() == ["id", "amount", "booked_on", "note"]
        amount = schema.columns[1]
        assert amount.type == "decimal128(18, 2)"
        assert amount.logical == "decimal(18,2)"
        assert schema.columns[0].nullable is False

    def test_fingerprint_is_stable(self, corpus: dict[str, Path]) -> None:
        """Fingerprint is stable."""
        first = parquet_schema(corpus["parquet"]).fingerprint()
        second = parquet_schema(corpus["parquet"]).fingerprint()
        assert first == second
        assert len(first) == 64
        assert first != parquet_schema(corpus["parquet_drift"]).fingerprint()

    def test_values_are_exact(self, corpus: dict[str, Path]) -> None:
        """Values are exact."""
        rows = read_parquet(corpus["parquet"])
        assert parquet_row_count(corpus["parquet"]) == 2
        assert rows[0]["amount"] == Decimal("1234.56")
        assert rows[1]["amount"] == Decimal("0.10")
        assert rows[1]["note"] is None

    def test_batches_respect_the_batch_size(self, corpus: dict[str, Path]) -> None:
        """Batches respect the batch size."""
        sizes = [batch.num_rows for batch in iter_parquet(corpus["parquet_big"], batch_size=30_000)]
        assert sum(sizes) == 200_000
        assert max(sizes) <= 30_000
        assert len(sizes) >= 7

    def test_a_broken_file_is_reported(self, tmp_path: Path) -> None:
        """A broken file is reported."""
        broken = tmp_path / "broken.parquet"
        broken.write_bytes(b"not a parquet file")
        with pytest.raises(ReaderError) as error:
            parquet_schema(broken)
        assert error.value.code == "OMNI-RDR-061"

    def test_missing_file_is_reported(self, tmp_path: Path) -> None:
        """Missing file is reported."""
        with pytest.raises(ReaderError) as error:
            parquet_schema(tmp_path / "absent.parquet")
        assert error.value.code == "OMNI-RDR-060"


class TestAvro:
    """TestAvro."""

    def test_schema_logical_types(self, corpus: dict[str, Path]) -> None:
        """Schema logical types."""
        schema = avro_schema(corpus["avro"])
        assert schema.names() == ["id", "amount", "booked_on", "note"]
        assert schema.columns[1].logical == "decimal(18,2)"
        assert schema.columns[2].logical == "date"
        assert schema.columns[3].nullable is True

    def test_records_are_exact(self, corpus: dict[str, Path]) -> None:
        """Records are exact."""
        rows = read_avro(corpus["avro"])
        assert len(rows) == 2
        assert rows[0]["amount"] == Decimal("1234.56")
        assert rows[1]["amount"] == Decimal("0.10")

    def test_limit_stops_early(self, corpus: dict[str, Path]) -> None:
        """Limit stops early."""
        assert len(read_avro(corpus["avro"], limit=1)) == 1


class TestSchemaDrift:
    """TestSchemaDrift."""

    def test_every_drift_is_named(self, corpus: dict[str, Path]) -> None:
        """Every drift is named."""
        before = parquet_schema(corpus["parquet"])
        after = parquet_schema(corpus["parquet_drift"])
        drifts = {(drift.kind, drift.column) for drift in compare(before, after)}
        assert ("removed", "note") in drifts
        assert ("type_changed", "amount") in drifts
        assert ("added", "source") in drifts
        assert len(drifts) == 3

    def test_avro_drift_is_named(self, corpus: dict[str, Path], tmp_path: Path) -> None:
        """A changed Avro schema drifts the same way a Parquet one does."""
        changed = {
            "type": "record",
            "name": "Row",
            "fields": [
                {"name": "id", "type": "long"},
                {"name": "amount", "type": "double"},
                {"name": "booked_on", "type": {"type": "int", "logicalType": "date"}},
            ],
        }
        target = tmp_path / "changed.avro"
        with target.open("wb") as handle:
            fastavro.writer(handle, changed, [{"id": 1, "amount": 1.5, "booked_on": 20_000}])
        before = avro_schema(corpus["avro"])
        drifts = {(drift.kind, drift.column) for drift in compare(before, avro_schema(target))}
        assert ("type_changed", "amount") in drifts
        assert ("removed", "note") in drifts

    def test_identical_schemas_do_not_drift(self, corpus: dict[str, Path]) -> None:
        """Identical schemas do not drift."""
        schema = parquet_schema(corpus["parquet"])
        assert compare(schema, schema) == []
