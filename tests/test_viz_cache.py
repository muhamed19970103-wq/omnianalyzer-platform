"""The aggregate cache: same answer, cheaper, and never for a different question."""

from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from omni.viz.cache import CACHE_TIMING, AggregateCache, CachedDashboard
from omni.viz.crossfilter import CrossFilterEngine
from omni.viz.dashboard import Selection

DATASET = "b" * 64


def frame(rows: int = 800) -> pd.DataFrame:
    """A frame small enough to check the cache against the engine."""
    rng = np.random.default_rng(11)
    return pd.DataFrame(
        {
            "region": rng.integers(0, 3, rows).astype("int64"),
            "x": rng.normal(0, 1, rows),
            "y": rng.normal(0, 1, rows),
            "v": rng.random(rows),
        }
    )


def engine(data: pd.DataFrame | None = None) -> CrossFilterEngine:
    """A fresh engine, standing in for a new session."""
    connection = duckdb.connect()
    connection.register("src", data if data is not None else frame())
    return CrossFilterEngine(connection)


def dashboard(
    tmp_path: Path, *, ttl: float | None = 86_400.0, max_entries: int = 64
) -> CachedDashboard:
    """A cached dashboard over a new engine and a cache on disk."""
    cache = AggregateCache(tmp_path / "cache", ttl_seconds=ttl, max_entries=max_entries)
    return CachedDashboard(engine(), cache, dataset_hash=DATASET)


def test_second_session_answers_from_the_cache(tmp_path: Path) -> None:
    first = dashboard(tmp_path)
    live_frames, _ = first.refresh()
    cached_frames, timing = dashboard(tmp_path).refresh()
    assert first.stats.misses == 1
    assert first.stats.writes == 1
    assert timing.operation == CACHE_TIMING
    assert timing.rows_out == live_frames.rows
    pd.testing.assert_frame_equal(live_frames.categories, cached_frames.categories)
    pd.testing.assert_frame_equal(live_frames.bins, cached_frames.bins)
    assert cached_frames.rows == live_frames.rows
    assert cached_frames.total == live_frames.total


def test_cached_total_equals_the_engine_total(tmp_path: Path) -> None:
    data = frame()
    expected = engine(data).refresh()[0]
    cached = dashboard(tmp_path).refresh()[0]
    assert cached.total == expected.total
    assert cached.rows == expected.rows
    assert int(cached.bins["n"].sum()) == expected.rows


def test_a_different_selection_is_a_different_entry(tmp_path: Path) -> None:
    cached = dashboard(tmp_path)
    cached.refresh()
    cached.refresh([Selection(field="region", values=("2",))])
    assert cached.stats.misses == 2
    assert cached.stats.hits == 0
    assert len(list((tmp_path / "cache").glob("*.json"))) == 2


def test_the_dataset_hash_is_part_of_the_key(tmp_path: Path) -> None:
    cache = AggregateCache(tmp_path / "cache")
    one = cache.key(dataset_hash="a" * 64, query="dashboard_refresh")
    other = cache.key(dataset_hash="b" * 64, query="dashboard_refresh")
    assert one != other


def test_the_key_does_not_depend_on_mapping_order(tmp_path: Path) -> None:
    cache = AggregateCache(tmp_path / "cache")
    left = cache.key(
        dataset_hash=DATASET,
        query="dashboard_refresh",
        extras={"bins": (120, 90), "category_field": "region"},
    )
    right = cache.key(
        dataset_hash=DATASET,
        query="dashboard_refresh",
        extras={"category_field": "region", "bins": (120, 90)},
    )
    assert left == right


def test_a_stale_entry_is_a_miss(tmp_path: Path) -> None:
    cached = dashboard(tmp_path, ttl=0.0)
    cached.refresh()
    time.sleep(0.02)
    cached.refresh()
    assert cached.stats.expired == 1
    assert cached.stats.hits == 0


def test_the_cache_keeps_its_size_limit(tmp_path: Path) -> None:
    cache = AggregateCache(tmp_path / "cache", max_entries=2)
    for index in range(3):
        cache.put(cache.key(dataset_hash=DATASET, query=f"q{index}"), {"rows": index})
        time.sleep(0.01)
    remaining = sorted((tmp_path / "cache").glob("*.json"))
    assert len(remaining) == 2
    assert cache.stats.evictions == 1
    assert cache.get(cache.key(dataset_hash=DATASET, query="q0")) is None


def test_a_corrupt_record_is_dropped_and_recomputed(tmp_path: Path) -> None:
    cached = dashboard(tmp_path)
    key = cached.cache.key(dataset_hash=DATASET, query="dashboard_refresh")
    path = tmp_path / "cache" / f"{key}.json"
    path.write_text("{not json", encoding="utf-8")
    frames, timing = cached.refresh()
    assert cached.stats.corrupt == 1
    assert timing.operation != CACHE_TIMING
    assert frames.rows > 0
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == 1


def test_a_write_leaves_no_temporary_files(tmp_path: Path) -> None:
    cache = AggregateCache(tmp_path / "cache")
    cache.put(cache.key(dataset_hash=DATASET, query="q"), {"rows": 1})
    assert list((tmp_path / "cache").glob("*.tmp")) == []
    assert len(list((tmp_path / "cache").glob("*.json"))) == 1


def test_clear_removes_every_record(tmp_path: Path) -> None:
    cache = AggregateCache(tmp_path / "cache")
    cache.put(cache.key(dataset_hash=DATASET, query="q"), {"rows": 1})
    assert cache.clear() == 1
    assert list((tmp_path / "cache").glob("*.json")) == []
