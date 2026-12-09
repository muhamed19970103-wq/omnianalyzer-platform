"""What a notebook shows: a profile, a chart, a batch — as HTML, text and JSON.

A notebook front end displays whatever object a cell returns, using
``_repr_html_`` when the object has one and the plain ``repr`` otherwise. These
three views carry both, plus ``to_dict`` for the code that would rather have the
numbers than the picture. The HTML is built here with ``html.escape`` on every
value that came out of the file, because a column name is file content and a
file can be hostile.
"""

from __future__ import annotations

import base64
import hashlib
import html
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.analysis.profile import ColumnProfile, DatasetProfile
from omni.api import load_table, profile_table, render_chart
from omni.batch import BatchResult, run_batch
from omni.viz.models import ChartSpec

#: How many batch rows the HTML shows before it says the rest are in ``to_dict``.
SHOWN = 25


def _escaped(value: str) -> str:
    """Escape file content before it goes into HTML."""
    return html.escape(value, quote=True)


def _table(caption: str, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """A right-to-left table with an escaped caption, header and cells."""
    head = "".join(f"<th>{_escaped(name)}</th>" for name in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_escaped(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return (
        f'<table class="omni" dir="rtl">'
        f"<caption>{_escaped(caption)}</caption>"
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    )


def _column_row(column: ColumnProfile) -> tuple[str, ...]:
    """One column as the cells of a table row."""
    top = ", ".join(f"{value} ({count})" for value, count in column.top_values) or "-"
    share = f"{column.null_share * 100:.1f}%"
    return (
        column.name,
        column.kind,
        column.dtype,
        f"{column.nulls} ({share})",
        str(column.distinct),
        column.minimum or "-",
        column.maximum or "-",
        column.total or "-",
        column.mean or "-",
        top,
    )


@dataclass(frozen=True)
class ProfileView:
    """A file's profile, with the digest of the bytes it was measured from."""

    source: str
    sha256: str
    profile: DatasetProfile

    def to_dict(self) -> dict[str, Any]:
        """The profile as plain data, with the file it came from."""
        data = self.profile.to_dict()
        data["source"] = self.source
        data["sha256"] = self.sha256
        return data

    def __str__(self) -> str:
        """A plain-text table, for a session with no notebook in front of it."""
        lines = [
            f"{self.source}  sha256={self.sha256[:12]}  "
            f"rows={self.profile.rows}  columns={self.profile.columns}"
        ]
        for column in self.profile.profiles:
            lines.append(
                f"  {column.name}  {column.kind}  nulls={column.nulls}  "
                f"distinct={column.distinct}  total={column.total or '-'}"
            )
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """The profile as an HTML table a notebook can display."""
        rows = [_column_row(column) for column in self.profile.profiles]
        headers = (
            "العمود",
            "النوع",
            "dtype",
            "فراغات",
            "قيم مختلفة",
            "أقل",
            "أكبر",
            "الإجمالي",
            "المتوسط",
            "الأكثر تكرارًا",
        )
        caption = (
            f"{self.source} — {self.profile.rows} صف، {self.profile.columns} عمود، "
            f"sha256 {self.sha256[:12]}"
        )
        return _table(caption, headers, rows)


@dataclass(frozen=True)
class ChartView:
    """A chart written to disk, with the spec it was drawn from and its digest."""

    path: Path
    spec: ChartSpec
    sha256: str
    mime: str = "image/png"

    def to_dict(self) -> dict[str, Any]:
        """The chart as plain data: where it is, what it is, and its hash."""
        return {
            "path": str(self.path),
            "mime": self.mime,
            "sha256": self.sha256,
            "chart_id": self.spec.chart_id,
            "title_ar": self.spec.title_ar,
            "title_en": self.spec.title_en,
            "dataset_hash": self.spec.data.dataset_hash,
        }

    def __str__(self) -> str:
        """Where the file is and what it hashes to."""
        return f"{self.path} ({self.mime}, sha256={self.sha256[:12]})"

    def _repr_html_(self) -> str:
        """The picture itself, embedded, or a line pointing at the file."""
        if self.mime != "image/png":  # pragma: no cover - only png is embedded
            return f"<p>{_escaped(str(self.path))}</p>"
        payload = base64.b64encode(self.path.read_bytes()).decode("ascii")
        alt = _escaped(f"{self.spec.title_ar} / {self.spec.title_en}")
        return f'<img alt="{alt}" src="data:image/png;base64,{payload}">'


@dataclass(frozen=True)
class BatchView:
    """A batch result, with failures listed first where they can be seen."""

    result: BatchResult
    shown: int = SHOWN

    def to_dict(self) -> dict[str, Any]:
        """The whole batch, every file, in file-name order."""
        return self.result.to_dict()

    def __str__(self) -> str:
        """The counts, then one line per file."""
        lines = [
            f"{len(self.result.outcomes)} ملف: {self.result.succeeded} ناجح، "
            f"{self.result.failed} فاشل، {self.result.seconds:.2f} ثانية، "
            f"{self.result.workers} عامل"
        ]
        for item in self.result.outcomes:
            status = "ok" if item.ok else f"FAIL {item.error}"
            lines.append(f"  {item.name}  {status}")
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """Failures first, then the files that worked, up to ``shown`` rows."""
        ordered = sorted(self.result.outcomes, key=lambda item: item.ok)
        rows = [
            (
                item.name,
                "ناجح" if item.ok else "فاشل",
                str(item.rows),
                str(item.columns),
                item.sha256[:12] or "-",
                item.error or "-",
            )
            for item in ordered[: self.shown]
        ]
        headers = ("الملف", "الحالة", "صفوف", "أعمدة", "sha256", "السبب")
        caption = (
            f"{len(self.result.outcomes)} ملف: {self.result.succeeded} ناجح، "
            f"{self.result.failed} فاشل — معروض {len(rows)}، والباقي في to_dict()"
        )
        return _table(caption, headers, rows)


def profile_file(path: str | Path, *, top: int = 5) -> ProfileView:
    """Profile a CSV and return something a notebook can display."""
    table = load_table(path)
    return ProfileView(
        source=str(path),
        sha256=table.sha256,
        profile=profile_table(table, top=top),
    )


def chart_file(
    path: str | Path,
    *,
    x: str,
    y: str,
    out: str | Path,
    mark: str = "bar",
    title_ar: str = "رسم",
    title_en: str = "Chart",
) -> ChartView:
    """Draw one chart from a CSV and return it ready to display."""
    table = load_table(path)
    spec = render_chart(
        table, x=x, y=y, out=out, mark=mark, title_ar=title_ar, title_en=title_en, fmt="png"
    )
    written = Path(out)
    digest = hashlib.sha256(written.read_bytes()).hexdigest()
    return ChartView(path=written, spec=spec, sha256=digest)


def batch_folder(
    folder: str | Path,
    *,
    pattern: str = "*.csv",
    workers: int = 4,
    manifest: str | Path | None = None,
) -> BatchView:
    """Profile every file in a folder and return the batch ready to display."""
    return BatchView(result=run_batch(folder, pattern=pattern, workers=workers, manifest=manifest))
