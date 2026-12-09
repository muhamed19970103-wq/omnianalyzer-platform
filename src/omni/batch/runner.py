"""Profile every CSV in a folder, one file failing without stopping the rest.

Each file is an independent unit: it is loaded, hashed and profiled on its own,
and a file that cannot be read becomes a failed outcome with its reason rather
than an exception that abandons the other 999. The result carries the sha256 of
every file it read, so a batch report can be traced to the exact bytes.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omni.api import load_table, profile_table


@dataclass(frozen=True)
class FileOutcome:
    """What happened to one file."""

    name: str
    ok: bool
    sha256: str = ""
    rows: int = 0
    columns: int = 0
    error: str = ""


@dataclass(frozen=True)
class BatchResult:
    """The whole batch: one outcome per file, in file-name order."""

    outcomes: tuple[FileOutcome, ...]
    seconds: float
    workers: int
    manifest: Path | None = field(default=None)

    @property
    def succeeded(self) -> int:
        """How many files were profiled."""
        return sum(1 for item in self.outcomes if item.ok)

    @property
    def failed(self) -> int:
        """How many files could not be read."""
        return len(self.outcomes) - self.succeeded

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "files": len(self.outcomes),
            "succeeded": self.succeeded,
            "failed": self.failed,
            "seconds": round(self.seconds, 3),
            "workers": self.workers,
            "outcomes": [
                {
                    "name": item.name,
                    "ok": item.ok,
                    "sha256": item.sha256,
                    "rows": item.rows,
                    "columns": item.columns,
                    "error": item.error,
                }
                for item in self.outcomes
            ],
        }


def _one(path: Path) -> FileOutcome:
    """Load and profile one file, turning any failure into an outcome."""
    try:
        table = load_table(path)
        profile = profile_table(table)
    except Exception as error:  # one bad file must not stop the batch
        return FileOutcome(name=path.name, ok=False, error=f"{type(error).__name__}: {error}")
    return FileOutcome(
        name=path.name,
        ok=True,
        sha256=table.sha256,
        rows=profile.rows,
        columns=profile.columns,
    )


def run_batch(
    folder: str | Path,
    *,
    pattern: str = "*.csv",
    workers: int = 4,
    manifest: str | Path | None = None,
) -> BatchResult:
    """Profile every file in ``folder`` matching ``pattern``; write a manifest if asked."""
    from omni.commercial.guards import require  # noqa: PLC0415 - see guards

    require("batch")
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"not a folder: {root}")
    if workers < 1:
        raise ValueError("workers must be at least 1")
    files = sorted(path for path in root.glob(pattern) if path.is_file())
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = tuple(pool.map(_one, files))
    result = BatchResult(
        outcomes=outcomes,
        seconds=time.perf_counter() - started,
        workers=workers,
        manifest=Path(manifest) if manifest else None,
    )
    if result.manifest is not None:
        result.manifest.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result
