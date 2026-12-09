"""Cross-session cache for dashboard aggregates.

Reopening a dashboard tomorrow should not rescan ten million rows for a view
nobody changed. Entries are content addressed: the key carries the dataset
hash, the query shape and the selections, so an entry can never answer a
question it was not computed for. Records are plain JSON, written atomically
and evicted by last use, which keeps the promise that a cached number is the
same number the engine would return now.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from omni.viz.crossfilter import CrossFilterEngine, DashboardFrames, FilterTiming
from omni.viz.dashboard import Selection

__all__ = ["AggregateCache", "CacheStats", "CachedDashboard"]

FORMAT_VERSION = 1
CACHE_SUFFIX = ".json"
KEY_HEX_LENGTH = 64
CACHE_TIMING = "dashboard_refresh_cached"


@dataclass
class CacheStats:
    """What the cache did, so a report can quote it."""

    hits: int = 0
    misses: int = 0
    writes: int = 0
    evictions: int = 0
    corrupt: int = 0
    expired: int = 0

    def as_dict(self) -> dict[str, int]:
        """Plain mapping for a report line."""
        return {
            "hits": self.hits,
            "misses": self.misses,
            "writes": self.writes,
            "evictions": self.evictions,
            "corrupt": self.corrupt,
            "expired": self.expired,
        }


def _canonical(value: Any) -> Any:
    """A form whose JSON text cannot depend on key order or float printing."""
    if isinstance(value, Mapping):
        return {str(key): _canonical(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, int):
        return value
    return str(value)


def _selection_dict(selection: Selection | Any) -> dict[str, Any]:
    """A selection as data, whatever the model version hands us."""
    dump = getattr(selection, "model_dump", None)
    if callable(dump):
        payload = dump(mode="json")
        return dict(payload) if isinstance(payload, dict) else {"value": str(payload)}
    return {"value": str(selection)}


def _encode_frames(frames: DashboardFrames, timing: FilterTiming) -> dict[str, Any]:
    """A dashboard's frames as JSON data."""
    return {
        "categories": frames.categories.to_dict(orient="records"),
        "bins": frames.bins.to_dict(orient="records"),
        "category_dtypes": {
            column: str(dtype) for column, dtype in frames.categories.dtypes.items()
        },
        "bin_dtypes": {column: str(dtype) for column, dtype in frames.bins.dtypes.items()},
        "rows": int(frames.rows),
        "total": float(frames.total),
        "rows_in": int(timing.rows_in),
        "elapsed_ms": float(timing.elapsed_ms),
    }


def _restore_dtypes(frame: pd.DataFrame, dtypes: Any) -> pd.DataFrame:
    """Give back the column types the engine produced, so frames compare equal."""
    if not isinstance(dtypes, Mapping) or not len(frame.columns):
        return frame
    wanted = {str(column): str(dtype) for column, dtype in dtypes.items()}
    present = {column: dtype for column, dtype in wanted.items() if column in frame.columns}
    return frame.astype(present) if present else frame


def _decode_frames(payload: Mapping[str, Any]) -> tuple[DashboardFrames, FilterTiming]:
    """Rebuild the frames a cached record holds."""
    categories = pd.DataFrame(list(payload.get("categories") or []), columns=["category", "n"])
    bins = pd.DataFrame(list(payload.get("bins") or []), columns=["x", "y", "n"])
    categories = _restore_dtypes(categories, payload.get("category_dtypes"))
    bins = _restore_dtypes(bins, payload.get("bin_dtypes"))
    rows = int(payload.get("rows", 0))
    frames = DashboardFrames(categories, bins, rows, float(payload.get("total", 0.0)))
    timing = FilterTiming(CACHE_TIMING, 0.0, int(payload.get("rows_in", 0)), rows)
    return frames, timing


class AggregateCache:
    """A directory of aggregate results keyed by what produced them."""

    def __init__(
        self,
        root: Path | str,
        *,
        ttl_seconds: float | None = 86_400.0,
        max_entries: int = 64,
    ) -> None:
        """Bind the cache to a directory, a lifetime and a size limit."""
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._ttl = ttl_seconds
        self._max = max(1, max_entries)
        self.stats = CacheStats()

    @property
    def root(self) -> Path:
        """Where the records live."""
        return self._root

    def key(
        self,
        *,
        dataset_hash: str,
        query: str,
        selections: Sequence[Selection | Any] = (),
        extras: Mapping[str, Any] | None = None,
    ) -> str:
        """The content address of one answer: data, query, filters and shape."""
        payload = {
            "format": FORMAT_VERSION,
            "dataset_hash": dataset_hash,
            "query": query,
            "selections": [_canonical(_selection_dict(item)) for item in selections],
            "extras": _canonical(dict(extras or {})),
        }
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        """The stored payload, or None when it is absent, stale or unreadable."""
        path = self._path(key)
        if not path.is_file():
            self.stats.misses += 1
            return None
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.stats.corrupt += 1
            self.stats.misses += 1
            path.unlink(missing_ok=True)
            return None
        if not isinstance(record, dict) or record.get("format") != FORMAT_VERSION:
            self.stats.corrupt += 1
            self.stats.misses += 1
            path.unlink(missing_ok=True)
            return None
        created = float(record.get("created_at", 0.0))
        if self._ttl is not None and time.time() - created > self._ttl:
            self.stats.expired += 1
            self.stats.misses += 1
            path.unlink(missing_ok=True)
            return None
        os.utime(path, None)
        self.stats.hits += 1
        payload = record.get("payload")
        return payload if isinstance(payload, dict) else None

    def put(self, key: str, payload: Mapping[str, Any]) -> None:
        """Store one payload atomically, then keep the cache inside its limit."""
        record = {
            "format": FORMAT_VERSION,
            "created_at": time.time(),
            "payload": dict(payload),
        }
        text = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        path = self._path(key)
        temporary = path.with_name(f"{path.name}.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        self.stats.writes += 1
        self._evict()

    def clear(self) -> int:
        """Drop every record; returns how many were removed."""
        removed = 0
        for path in self._root.glob(f"*{CACHE_SUFFIX}"):
            path.unlink(missing_ok=True)
            removed += 1
        return removed

    def _path(self, key: str) -> Path:
        """One record's file, named by its content address."""
        if len(key) != KEY_HEX_LENGTH or any(
            character not in "0123456789abcdef" for character in key
        ):
            raise ValueError(f"cache key must be a sha256 hex digest, got {key!r}")
        return self._root / f"{key}{CACHE_SUFFIX}"

    def _evict(self) -> None:
        """Remove the least recently used records beyond the size limit."""
        records = sorted(
            self._root.glob(f"*{CACHE_SUFFIX}"),
            key=lambda path: path.stat().st_mtime,
        )
        while len(records) > self._max:
            oldest = records.pop(0)
            oldest.unlink(missing_ok=True)
            self.stats.evictions += 1


class CachedDashboard:
    """A dashboard that answers a repeated view without rescanning."""

    def __init__(
        self, engine: CrossFilterEngine, cache: AggregateCache, *, dataset_hash: str
    ) -> None:
        """Wrap an engine and a cache for one dataset."""
        self._engine = engine
        self._cache = cache
        self._dataset_hash = dataset_hash

    @property
    def cache(self) -> AggregateCache:
        """The cache this dashboard answers from."""
        return self._cache

    @property
    def stats(self) -> CacheStats:
        """The cache's counters."""
        return self._cache.stats

    def refresh(
        self, selections: Sequence[Selection] = (), **kwargs: Any
    ) -> tuple[DashboardFrames, FilterTiming]:
        """The same frames the engine would return, from the cache when it can."""
        key = self._cache.key(
            dataset_hash=self._dataset_hash,
            query="dashboard_refresh",
            selections=list(selections),
            extras=kwargs,
        )
        cached = self._cache.get(key)
        if cached is not None:
            return _decode_frames(cached)
        frames, timing = self._engine.refresh(selections, **kwargs)
        self._cache.put(key, _encode_frames(frames, timing))
        return frames, timing
