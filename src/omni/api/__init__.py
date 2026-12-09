"""The Python API: the calls a script needs, named once and kept stable.

The engine has hundreds of functions; a script should not have to learn which
of them are the entry points. This module names them, and the names are a
contract: ``API_VERSION`` moves only when one of them changes meaning or
disappears, and ``tests/test_api_contract.py`` holds the exact list so a name
cannot slip in or out unnoticed.

Everything here is plain data in, plain data out, with no Qt and no window. A
number that comes back carries the same provenance it carries inside the app:
the profile names the columns it measured, and a rendered chart's spec carries
the sha256 of the file it was drawn from.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from omni.analysis.profile import DatasetProfile, profile_frame
from omni.core.exceptions import OmniError
from omni.core.ids import sha256_file
from omni.dataset.frame import Dataset, load_csv
from omni.imports.service import ImportPreview, ImportRequest, preview
from omni.plugins.registry import PluginRegistry
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import render

#: Bumped only when a call below changes meaning or goes away.
API_VERSION = 1

__all__ = [
    "API_VERSION",
    "LoadedTable",
    "load_plugins",
    "load_table",
    "preview_file",
    "profile_table",
    "render_chart",
]


@dataclass(frozen=True)
class LoadedTable:
    """A file loaded once, with the digest of the bytes it was read from."""

    name: str
    frame: pl.DataFrame
    sha256: str
    row_count: int
    columns: tuple[str, ...]


def load_table(path: str | Path) -> LoadedTable:
    """Read a CSV into memory and record the digest of the exact bytes read.

    The digest is what later steps cite: a profile or a chart built from this
    table can be traced back to this file as it was at this moment.
    """
    target = Path(path)
    loaded: Dataset = load_csv(target)
    digest = sha256_file(target)
    frame = pl.from_arrow(loaded.table)
    if not isinstance(frame, pl.DataFrame):  # pragma: no cover - a table converts to a frame
        raise OmniError("the loaded table did not convert to a frame")
    return LoadedTable(
        name=target.name,
        frame=frame,
        sha256=digest.sha256,
        row_count=loaded.num_rows,
        columns=tuple(loaded.column_names),
    )


def profile_table(table: LoadedTable, *, top: int = 5) -> DatasetProfile:
    """Profile every column of a loaded table."""
    return profile_frame(table.frame, top=top)


def preview_file(path: str | Path, *, table_name: str = "preview") -> ImportPreview:
    """What the import engine would make of this file, without importing it."""
    return preview(ImportRequest(path=Path(path), table_name=table_name))


def load_plugins(folder: str | Path) -> tuple[PluginRegistry, tuple[str, ...]]:
    """Load the plugins in a folder, and hand back the ones refused with the reason."""
    return PluginRegistry.from_directory(Path(folder))


def render_chart(
    table: LoadedTable,
    *,
    x: str,
    y: str,
    out: str | Path,
    mark: str = "bar",
    title_ar: str = "رسم",
    title_en: str = "Chart",
    fmt: str = "png",
) -> ChartSpec:
    """Draw one chart from a loaded table and return the spec it was drawn from."""
    missing = [name for name in (x, y) if name not in table.columns]
    if missing:
        raise ValueError(
            f"الأعمدة مش موجودة: {', '.join(missing)} — الموجود: {', '.join(table.columns)}"
        )
    spec = ChartSpec(
        chart_id=f"api:{Path(table.name).stem}",
        title_ar=title_ar,
        title_en=title_en,
        mark=MarkType(mark),
        data=DataRef(
            dataset_id=table.name,
            dataset_hash=table.sha256,
            row_count=table.row_count,
            columns=list(table.columns),
        ),
        encoding={
            Channel.X: FieldRef(field=x, dtype=str(table.frame.schema[x])),
            Channel.Y: FieldRef(field=y, dtype=str(table.frame.schema[y])),
        },
        created_at=datetime.now(UTC),
        provenance_node_id="node:api",
    )
    render(spec, table.frame, out, fmt=fmt)
    return spec


def api_surface() -> dict[str, Any]:
    """The version and the names, for a script that checks what it is talking to."""
    return {"api_version": API_VERSION, "names": sorted(__all__)}
