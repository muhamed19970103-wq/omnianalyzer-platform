"""Three small projects, built from a fixed seed, ready to open."""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

SEED = 20260101
MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو")
REGIONS = ("القاهرة", "الجيزة", "الإسكندرية", "المنصورة")
ITEMS = ("أثاث", "أجهزة", "مستلزمات", "خدمات")
LEDGER_ROWS = 36
SALES_ROWS = 24
STOCK_ROWS = 20


def app_data_dir() -> Path:
    """Where this program may write on the user's machine.

    Never the install folder: on Windows that is ``Program Files``, which an
    ordinary user cannot write to. ``%LOCALAPPDATA%`` is the writable place, and
    ``OMNI_APP_DATA`` overrides it for a test or a portable run.
    """
    chosen = os.environ.get("OMNI_APP_DATA")
    if chosen:
        return Path(chosen)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME")
    if base:
        return Path(base) / "OmniAnalyzer"
    return Path.home() / ".local" / "state" / "OmniAnalyzer"


def _card(mark: str, title: str, span: int, row: int, column: int) -> dict[str, Any]:
    """One design card in the designer's own format."""
    return {"mark": mark, "title": title, "span": span, "row": row, "column": column}


@dataclass(frozen=True)
class SampleProject:
    """One ready project: its tables, its design and the story it tells."""

    project_id: str
    name: str
    description: str
    persona: str
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    design: dict[str, Any] = field(default_factory=dict)

    def as_payload(self) -> dict[str, Any]:
        """The project as plain data, with row counts instead of frames."""
        return {
            "id": self.project_id,
            "name": self.name,
            "description": self.description,
            "persona": self.persona,
            "tables": {name: len(frame) for name, frame in self.tables.items()},
            "design": self.design,
        }


def _ledger() -> pd.DataFrame:
    """A small ledger: month, account, region, amount, source document."""
    rng = random.Random(SEED)  # noqa: S311 - sample data, not a secret
    rows = []
    for index in range(LEDGER_ROWS):
        rows.append(
            {
                "الشهر": MONTHS[index % len(MONTHS)],
                "الحساب": f"حساب {100 + index % 7}",
                "المنطقة": REGIONS[index % len(REGIONS)],
                "المبلغ": round(rng.uniform(5_000, 120_000), 2),
                "المستند": f"INV-{1000 + index}",
            }
        )
    return pd.DataFrame(rows)


def _sales() -> pd.DataFrame:
    """Quarterly sales by region and item."""
    rng = random.Random(SEED + 1)  # noqa: S311 - sample data
    rows = []
    for index in range(SALES_ROWS):
        quantity = rng.randint(5, 90)
        price = round(rng.uniform(150, 900), 2)
        rows.append(
            {
                "الشهر": MONTHS[index % len(MONTHS)],
                "المنطقة": REGIONS[index % len(REGIONS)],
                "الصنف": ITEMS[index % len(ITEMS)],
                "الكمية": quantity,
                "السعر": price,
                "الإيراد": round(quantity * price, 2),
            }
        )
    return pd.DataFrame(rows)


def _stock() -> pd.DataFrame:
    """Stock movements: opening, in, out, closing."""
    rng = random.Random(SEED + 2)  # noqa: S311 - sample data
    rows = []
    for index in range(STOCK_ROWS):
        opening = rng.randint(20, 400)
        received = rng.randint(0, 120)
        issued = rng.randint(0, 100)
        rows.append(
            {
                "الصنف": f"صنف {index + 1}",
                "الرصيد الافتتاحي": opening,
                "الوارد": received,
                "المنصرف": issued,
                "الرصيد الختامي": opening + received - issued,
            }
        )
    return pd.DataFrame(rows)


_PROJECTS: tuple[SampleProject, ...] = (
    SampleProject(
        project_id="ledger-sample",
        name="دفتر أستاذ تجريبي",
        description="36 قيدًا على 6 أشهر وأربع مناطق، مع أرقام مستندات — مناسب لتجربة المراجعة.",
        persona="محاسب قانوني",
        tables={"الدفتر": _ledger()},
        design={
            "version": 1,
            "cards": [
                _card("column", "المبلغ حسب الشهر", 6, 0, 0),
                _card("heatmap", "التوزيع حسب المنطقة", 6, 0, 1),
            ],
            "filters": [{"field": "الشهر", "low": None, "high": None}],
        },
    ),
    SampleProject(
        project_id="sales-sample",
        name="مبيعات فصلية",
        description="24 سطر مبيعات بالمنطقة والصنف، مع الكمية والسعر والإيراد المحسوب.",
        persona="مدير مبيعات",
        tables={"المبيعات": _sales()},
        design={
            "version": 1,
            "cards": [
                _card("column", "الإيراد حسب الشهر", 8, 0, 0),
                _card("treemap", "الحصص حسب الصنف", 4, 0, 1),
            ],
            "filters": [{"field": "المنطقة", "low": None, "high": None}],
        },
    ),
    SampleProject(
        project_id="stock-sample",
        name="حركة مخزون",
        description="20 صنفًا مع رصيد افتتاحي ووارد ومنصرف ورصيد ختامي محسوب.",
        persona="مدير مخزون",
        tables={"المخزون": _stock()},
        design={
            "version": 1,
            "cards": [
                _card("bar", "الرصيد الختامي", 6, 0, 0),
                _card("line", "الوارد والمنصرف", 6, 0, 1),
            ],
            "filters": [],
        },
    ),
)


def list_projects() -> tuple[SampleProject, ...]:
    """Every sample project, in the order the welcome screen shows them."""
    return _PROJECTS


def get_project(project_id: str) -> SampleProject:
    """One sample by id; a missing id is an error, not an empty project."""
    for project in _PROJECTS:
        if project.project_id == project_id:
            return project
    raise KeyError(f"no sample project with id {project_id!r}")


def payloads() -> list[dict[str, Any]]:
    """The projects as plain dictionaries, ready for the interface."""
    return [project.as_payload() for project in _PROJECTS]


def materialise(project_id: str, directory: Path | str) -> dict[str, Path]:
    """Write the project's tables as UTF-8 CSV files and say where they went."""
    project = get_project(project_id)
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for name, frame in project.tables.items():
        path = target / f"{project.project_id}-{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8")
        written[name] = path
    return written
