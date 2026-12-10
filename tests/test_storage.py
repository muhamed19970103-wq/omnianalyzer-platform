"""Storage layer tests: crypto, store, budget, chunking, catalog, cache, versions, project."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pytest

from omni.core.errors import OmniError
from omni.storage.budget import BudgetError, MemoryBudget
from omni.storage.cache import ParsedResultCache, ParseKey, ipc_to_table, table_to_ipc
from omni.storage.catalog import Catalog, CatalogError
from omni.storage.chunking import ChunkScheduler
from omni.storage.crypto import EncryptionKey, OmniCryptoError, decrypt_stream, encrypt_stream
from omni.storage.project import Project, ProjectError
from omni.storage.store import ContentAddressedStore, StoreError
from omni.storage.versioning import VersionError, VersionStore

KIB = 1024


def sample_table(rows: int = 100) -> pa.Table:
    return pa.table(
        {
            "id": pa.array(range(rows), type=pa.int64()),
            "region": pa.array([f"r{i % 5}" for i in range(rows)]),
            "total": pa.array([i * 3 for i in range(rows)], type=pa.int64()),
        }
    )


# ---------------------------------------------------------------- crypto


def test_encrypt_decrypt_round_trip() -> None:
    key = EncryptionKey.generate()
    plaintext = b"invoice 2026-01 total 1234.50"
    sealed = key.encrypt(plaintext)
    assert key.decrypt(sealed) == plaintext
    assert plaintext not in sealed
    assert len(key.key_id) == 16


def test_wrong_key_and_tampering_are_rejected() -> None:
    key = EncryptionKey.generate()
    other = EncryptionKey.generate()
    sealed = key.encrypt(b"secret")
    with pytest.raises(OmniCryptoError):
        other.decrypt(sealed)
    tampered = sealed[:-1] + bytes([sealed[-1] ^ 0xFF])
    with pytest.raises(OmniCryptoError) as raised:
        key.decrypt(tampered)
    assert raised.value.code == "OMNI-STORE-015"
    with pytest.raises(OmniCryptoError):
        key.decrypt(sealed[:10])


def test_stream_encryption_round_trip_and_tamper(tmp_path: Path) -> None:
    key = EncryptionKey.generate()
    source = tmp_path / "big.bin"
    payload = os.urandom(300 * KIB)
    source.write_bytes(payload)
    sealed = tmp_path / "big.enc"
    chunks = encrypt_stream(source, sealed, key, chunk_size=64 * KIB)
    assert chunks == 5
    assert payload[:64] not in sealed.read_bytes()
    restored = tmp_path / "big.out"
    assert decrypt_stream(sealed, restored, key) == 5
    assert restored.read_bytes() == payload

    blob = bytearray(sealed.read_bytes())
    blob[-5] ^= 0xFF
    sealed.write_bytes(bytes(blob))
    with pytest.raises(OmniCryptoError):
        decrypt_stream(sealed, tmp_path / "bad.out", key)


def test_keyfile_round_trip_and_permissions(tmp_path: Path) -> None:
    key = EncryptionKey.generate()
    path = tmp_path / "keys" / "project.key"
    key.save(path)
    assert EncryptionKey.load(path).raw == key.raw
    if os.name != "nt":
        assert oct(path.stat().st_mode)[-3:] == "600"
    corrupted = json.loads(path.read_text())
    corrupted["key_id"] = "0" * 16
    path.write_text(json.dumps(corrupted))
    with pytest.raises(OmniCryptoError):
        EncryptionKey.load(path)


def test_passphrase_derivation_is_deterministic_with_same_salt() -> None:
    first, salt = EncryptionKey.from_passphrase("correct horse battery")
    second, _ = EncryptionKey.from_passphrase("correct horse battery", salt=salt)
    assert first.raw == second.raw
    with pytest.raises(OmniCryptoError):
        EncryptionKey.from_passphrase("short")


# ---------------------------------------------------------------- store


def test_store_round_trip_and_dedup(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path)
    data = b"region,total\ncairo,100\n" * 100
    first = store.put_bytes(data, media_type="text/csv")
    second = store.put_bytes(data, media_type="text/csv")
    assert first.key == second.key
    assert first.compression == "zstd"
    assert first.stored_size < first.size
    assert store.get_bytes(first.key) == data
    assert store.stats()["objects"] == 1
    assert store.verify(first.key) is True


def test_store_detects_corruption(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path)
    entry = store.put_bytes(b"x" * 500)
    path = store.path_for(entry.key)
    blob = bytearray(path.read_bytes())
    blob[-1] ^= 0xFF
    path.write_bytes(bytes(blob))
    assert store.verify(entry.key) is False
    with pytest.raises(StoreError):
        store.get_bytes(entry.key)


def test_store_rejects_bad_keys_and_missing_objects(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path)
    with pytest.raises(StoreError):
        store.path_for("not-a-key")
    with pytest.raises(StoreError):
        store.get_bytes("0" * 64)


def test_store_encryption_requires_the_key(tmp_path: Path) -> None:
    key = EncryptionKey.generate()
    store = ContentAddressedStore(tmp_path, key=key)
    entry = store.put_bytes(b"confidential payload")
    assert entry.encrypted is True
    assert entry.key_id == key.key_id
    assert store.get_bytes(entry.key) == b"confidential payload"
    plain_store = ContentAddressedStore(tmp_path)
    with pytest.raises(StoreError) as raised:
        plain_store.get_bytes(entry.key)
    assert raised.value.code == "OMNI-STORE-006"


def test_store_gc_removes_only_unreferenced(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path)
    keep = store.put_bytes(b"keep me")
    drop = store.put_bytes(b"drop me")
    removed = store.gc({keep.key})
    assert removed == [drop.key]
    assert store.has(keep.key)
    assert not store.has(drop.key)


def test_put_file_matches_put_bytes(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path)
    source = tmp_path / "in.csv"
    source.write_bytes(b"a,b\n1,2\n")
    entry = store.put_file(source, media_type="text/csv")
    assert store.get_bytes(entry.key) == source.read_bytes()


# ---------------------------------------------------------------- budget


def test_budget_enforces_the_limit_under_pressure() -> None:
    budget = MemoryBudget(limit_bytes=1000)
    budget.reserve(600)
    with pytest.raises(BudgetError) as raised:
        budget.reserve(500)
    assert raised.value.code == "OMNI-STORE-024"
    assert budget.refusals == 1
    assert budget.used_bytes == 600
    budget.release(600)
    budget.reserve(1000)
    assert budget.peak_bytes == 1000
    with pytest.raises(BudgetError):
        MemoryBudget(limit_bytes=0)


def test_budget_hold_releases_and_reports(tmp_path: Path) -> None:
    budget = MemoryBudget(limit_bytes=2048, spill_dir=tmp_path)
    with budget.hold(1024, what="batch"):
        assert budget.used_bytes == 1024
        assert budget.try_reserve(4096) is False
    assert budget.used_bytes == 0
    stats = budget.stats().to_dict()
    assert stats["limit_bytes"] == 2048
    assert stats["peak_bytes"] == 1024


def test_spill_writes_and_reads_back(tmp_path: Path) -> None:
    budget = MemoryBudget(limit_bytes=1, spill_dir=tmp_path)
    table = sample_table(50)
    spill = budget.spill(table, tag="t")
    assert spill.path.exists()
    assert spill.rows == 50
    assert spill.read().equals(table)
    assert sum(batch.num_rows for batch in spill.iter_batches(20)) == 50
    budget.cleanup()
    assert not spill.path.exists()
    assert budget.stats().spills == 1


# ---------------------------------------------------------------- chunking


def test_scheduler_plans_within_budget(tmp_path: Path) -> None:
    table = sample_table(10_000)
    budget = MemoryBudget(limit_bytes=64 * KIB, spill_dir=tmp_path)
    scheduler = ChunkScheduler(budget)
    plan = scheduler.plan(table)
    assert plan.spilled is True
    assert plan.batch_rows >= 1
    assert plan.batches == -(-table.num_rows // plan.batch_rows)


def test_map_reduce_equals_in_memory_result(tmp_path: Path) -> None:
    table = sample_table(5_000)
    budget = MemoryBudget(limit_bytes=128 * KIB, spill_dir=tmp_path)
    scheduler = ChunkScheduler(budget)

    def bump(batch: pa.Table) -> pa.Table:
        return batch.set_column(
            batch.schema.get_field_index("total"),
            "total",
            pc.add(batch["total"], 1),
        )

    def combine(parts: list[pa.Table]) -> pa.Table:
        return pa.concat_tables(parts)

    result = scheduler.map_reduce(table, map_fn=bump, reduce_fn=combine)
    expected = bump(table)
    assert result.num_rows == expected.num_rows
    assert result.column("total").to_pylist() == expected.column("total").to_pylist()
    assert budget.used_bytes == 0


# ---------------------------------------------------------------- catalog


def test_catalog_versions_and_history(tmp_path: Path) -> None:
    catalog = Catalog(tmp_path / "catalog.db")
    catalog.create_dataset("ds1", "sales")
    assert (
        catalog.add_version(
            "ds1",
            content_hash="a" * 64,
            object_key="a" * 64,
            rows=3,
            columns=({"name": "x", "type": "int64"},),
        )
        == 1
    )
    assert (
        catalog.add_version(
            "ds1",
            content_hash="b" * 64,
            object_key="b" * 64,
            rows=4,
            columns=({"name": "x", "type": "int64"},),
        )
        == 2
    )
    assert [row.version for row in catalog.history("ds1")] == [1, 2]
    assert catalog.latest_version("ds1").rows == 4
    assert catalog.integrity_check() == "ok"
    assert catalog.stats()["datasets"] == 1
    with pytest.raises(CatalogError):
        catalog.add_version(
            "missing", content_hash="c" * 64, object_key="c" * 64, rows=0, columns=()
        )
    catalog.close()


def test_catalog_transaction_rolls_back(tmp_path: Path) -> None:
    catalog = Catalog(tmp_path / "catalog.db")
    raised = False
    try:
        with catalog.transaction() as conn:
            conn.execute(
                "INSERT INTO datasets(dataset_id,name,created_at,created_by,current_version)"
                " VALUES ('x','x','now','t',0)"
            )
            raise RuntimeError("boom")  # noqa: TRY301 - the raise is the failure under test
    except RuntimeError:
        raised = True
    assert raised
    assert catalog.dataset_row("x") is None
    catalog.close()


# ---------------------------------------------------------------- cache


def test_cache_hit_miss_and_key_sensitivity(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path / "store")
    catalog = Catalog(tmp_path / "catalog.db")
    cache = ParsedResultCache(catalog, store)
    key = ParseKey.build(
        source_hash="a" * 64,
        parser_id="csv",
        parser_version="1",
        engine_version="0.1.0",
        options={"delimiter": ","},
    )
    table = sample_table(10)
    assert cache.get_table(key) is None
    cache.put_table(key, table)
    loaded = cache.get_table(key)
    assert loaded is not None
    assert loaded.equals(table)

    changed = ParseKey.build(
        source_hash="a" * 64,
        parser_id="csv",
        parser_version="2",
        engine_version="0.1.0",
        options={"delimiter": ","},
    )
    assert cache.get_table(changed) is None
    stats = cache.stats()
    assert stats.hits == 1
    assert stats.misses == 2
    assert cache.invalidate_source("a" * 64) == 1
    assert cache.get_table(key) is None
    catalog.close()


def test_cache_eviction_and_expiry(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path / "store")
    catalog = Catalog(tmp_path / "catalog.db")
    cache = ParsedResultCache(catalog, store, max_entries=1, ttl_seconds=60)
    first = ParseKey.build(
        source_hash="1" * 64, parser_id="csv", parser_version="1", engine_version="0.1.0"
    )
    second = ParseKey.build(
        source_hash="2" * 64, parser_id="csv", parser_version="1", engine_version="0.1.0"
    )
    cache.put_table(first, sample_table(5))
    cache.put_table(second, sample_table(6))
    assert cache.stats().entries == 1
    assert cache.evictions == 1
    with catalog.transaction() as conn:
        conn.execute("UPDATE cache_entries SET created_at = '2020-01-01T00:00:00+00:00'")
    assert cache.get_table(second) is None
    assert cache.stats().expirations == 1
    catalog.close()


# ---------------------------------------------------------------- versioning


def test_versioning_commit_materialise_and_diff(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path / "store")
    catalog = Catalog(tmp_path / "catalog.db")
    versions = VersionStore(catalog, store)
    dataset = versions.create_dataset("sales")
    first = versions.commit(dataset, sample_table(10))
    second = versions.commit(dataset, sample_table(20))
    assert first.version == 1
    assert second.version == 2
    assert second.parent_version == 1
    assert versions.materialise(second).num_rows == 20
    diff = versions.diff(dataset, 1, 2)
    assert diff["row_delta"] == 10
    assert diff["same_content"] is False
    same = versions.commit(dataset, sample_table(20))
    assert same.object_key == second.object_key
    assert same.version == 3
    with pytest.raises(VersionError):
        versions.commit("nope", sample_table(1))
    catalog.close()


# ---------------------------------------------------------------- project


def test_project_create_commit_and_reopen(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    project = Project.create(root, "تحليل المبيعات")
    dataset = project.versions.create_dataset("sales")
    version = project.commit_table(dataset, sample_table(30), operation_id="op-1")
    assert version.version == 1
    project.close()

    reopened = Project.open(root)
    assert reopened.manifest["name"] == "تحليل المبيعات"
    assert reopened.recovery.recovered is False
    latest = reopened.versions.latest(dataset)
    assert latest is not None
    assert latest.rows == 30
    assert reopened.versions.materialise(latest).num_rows == 30
    info = reopened.info()
    assert info["catalog"]["datasets"] == 1
    assert info["store"]["objects"] >= 1
    reopened.close()
    assert (root / "manifest.json").exists()


def test_project_refuses_foreign_directories(tmp_path: Path) -> None:
    root = tmp_path / "not-a-project"
    root.mkdir()
    (root / "notes.txt").write_text("hi")
    with pytest.raises(ProjectError):
        Project.open(root)
    with pytest.raises(ProjectError):
        Project.create(root, "x")


def test_project_encryption_requires_the_right_key(tmp_path: Path) -> None:
    root = tmp_path / "enc"
    key = EncryptionKey.generate()
    project = Project.create(root, "سري", encrypt=True, key=key)
    dataset = project.versions.create_dataset("secret")
    project.commit_table(dataset, sample_table(5))
    project.close()
    reopened = Project.open(root)
    assert reopened.info()["encrypted"] is True
    assert reopened.versions.latest(dataset).rows == 5
    reopened.close()
    with pytest.raises(ProjectError) as raised:
        Project.open(root, key=EncryptionKey.generate())
    assert raised.value.code == "OMNI-STORE-075"


def test_parse_key_digest_is_stable() -> None:
    key = ParseKey.build(
        source_hash="a" * 64,
        parser_id="csv",
        parser_version="1",
        engine_version="0.1.0",
        options={"b": 2, "a": 1},
    )
    same = ParseKey.build(
        source_hash="a" * 64,
        parser_id="csv",
        parser_version="1",
        engine_version="0.1.0",
        options={"a": 1, "b": 2},
    )
    assert key.digest() == same.digest()
    assert len(key.digest()) == 64


def test_table_ipc_round_trip() -> None:
    table = sample_table(7)
    assert table_to_ipc(table) != b""
    assert ipc_to_table(table_to_ipc(table)).equals(table)
    with pytest.raises(OmniError):
        ipc_to_table(b"not arrow")
