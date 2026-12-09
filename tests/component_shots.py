"""Render the design-system components at the design's own size, in both modes.

The library's acceptance is a picture: every component is built here with real
data, painted at the width it has in the approved mockup, and grabbed to a PNG.
``tests/test_ui_components_shots.py`` runs this and checks the files are real
images; the side-by-side comparison with the mockup is made from these files.

Run it on its own to look at the result::

    QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m tests.component_shots --out /tmp/shots
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from omni.ui import b_theme
from omni.ui.components import (
    Chip,
    Column,
    DataTable,
    FilterChipBar,
    Kpi,
    KpiStrip,
    StatusBadge,
    design,
)
from omni.ui.components.status import STATES

#: The width the mockup gives the content area, between the side panel and the
#: sidebar. Every shot is taken at this width so it can sit beside the mockup.
CONTENT_W = 775

#: The width the mockup's grid needs for its columns at their token widths; the
#: mockup itself is scrolled, so its two outer columns are only half in frame.
TABLE_W = 910

#: The rows the mockup's trial-balance grid shows, column by column.
ROWS: tuple[dict[str, object], ...] = (
    {
        "code": 1101,
        "name": "النقدية بالبنوك",
        "debit": 128450.00,
        "credit": None,
        "balance": 128450.00,
        "centre": "المركز الرئيسى",
        "pct": 1.2,
        "source": "D12_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 1102,
        "name": "البنك الأهلى — جارى 1234",
        "debit": 3842190.75,
        "credit": None,
        "balance": 3842190.75,
        "centre": "المركز الرئيسى",
        "pct": 34.6,
        "source": "D13_ميزان 2024",
        "state": "tagged",
    },
    {
        "code": 1201,
        "name": "عملاء تجاريون — محلى",
        "debit": 5120880.00,
        "credit": None,
        "balance": 5120880.00,
        "centre": "القاهرة",
        "pct": 46.1,
        "source": "D21_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 1202,
        "name": "عملاء — تصدير",
        "debit": 884220.50,
        "credit": None,
        "balance": 884220.50,
        "centre": "الإسكندرية",
        "pct": 8.0,
        "source": "D22_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 1301,
        "name": "مخزون تحت التشغيل",
        "debit": 2004300.00,
        "credit": None,
        "balance": 2004300.00,
        "centre": "المنصورة",
        "pct": 18.1,
        "source": "D25_ميزان 2024",
        "state": "review",
    },
    {
        "code": 1302,
        "name": "مخزون تام الصنع",
        "debit": 1244900.00,
        "credit": None,
        "balance": 1244900.00,
        "centre": "المنصورة",
        "pct": 11.2,
        "source": "D26_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 1401,
        "name": "أثاث ومعدات إدارية",
        "debit": 318000.00,
        "credit": None,
        "balance": 318000.00,
        "centre": "المركز الرئيسى",
        "pct": 2.9,
        "source": "D31_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 2101,
        "name": "موردون تجاريون",
        "debit": None,
        "credit": 3310660.00,
        "balance": -3310660.00,
        "centre": "القاهرة",
        "pct": 29.8,
        "source": "D32_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 2102,
        "name": "موردون — أوراق دفع",
        "debit": None,
        "credit": 612400.00,
        "balance": -612400.00,
        "centre": "القاهرة",
        "pct": 5.5,
        "source": "D33_ميزان 2024",
        "state": "ok",
    },
    {
        "code": 2201,
        "name": "ضريبة القيمة المضافة المستحقة",
        "debit": None,
        "credit": 412905.00,
        "balance": -412905.00,
        "centre": "المركز الرئيسى",
        "pct": 3.7,
        "source": "D34_ميزان 2024",
        "state": "diff",
    },
)

#: The columns the mockup's grid shows, with the mockup's own widths.
COLUMNS: tuple[Column, ...] = (
    Column("code", "الكود", design.metric("col_account_code_w")),
    Column("name", "اسم الحساب", design.metric("col_account_name_min_w"), "text", "start"),
    Column("debit", "مدين", design.metric("col_amount_w"), "number", "end"),
    Column("credit", "دائن", design.metric("col_amount_w"), "number", "end"),
    Column("balance", "الرصيد", design.metric("col_amount_w"), "number", "end"),
    Column("centre", "المركز", design.metric("col_center_w")),
    Column("pct", "نسبة", design.metric("col_pct_w"), "number", "end", 1),
    Column("source", "المصدر", design.metric("col_source_w"), "text", "end"),
    Column("state", "الحالة", design.metric("col_status_w"), "status", "center"),
)

#: The five measures the mockup's strip shows.
MEASURES: tuple[Kpi, ...] = (
    Kpi("المجمّعة/المحمّلة", 2481903, 12.6, (3.0, 3.4, 3.2, 3.8, 4.4, 4.2, 4.9, 5.2)),
    Kpi("القيود المرحّلة", 18742, 3.1, (2.2, 2.6, 2.4, 2.9, 3.0, 3.4, 3.2, 3.6)),
    Kpi("ملاحظات الفحص", 37, 18.9, (5.0, 4.6, 4.8, 4.1, 4.4, 3.8, 3.4, 3.0), "warning"),
    Kpi("حسابات غير مطابقة", 2, 18.9, (3.4, 3.2, 3.6, 3.1, 2.6, 2.4, 2.2, 2.0), "danger"),
    Kpi("تراجع", 4.8, 2.3, (2.6, 2.8, 2.5, 2.9, 3.1, 3.0, 3.3, 3.4), "warning"),
)

#: The filters the mockup's band shows.
CHIPS: tuple[Chip, ...] = (
    Chip("all", "كل الحسابات", True),
    Chip("debit", "مدين"),
    Chip("credit", "دائن"),
    Chip("idle", "بلا حركة"),
    Chip("gap", "فرق غير مطابق", False, "danger", "12,450.00"),
)


def _app() -> QApplication:
    """One application, Arabic first and right to left, as the product runs."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    created = QApplication([])
    created.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    return created


def _frame(widget: QWidget, height: int, width: int = CONTENT_W) -> QWidget:
    """Put a component on the design's canvas colour so the shot reads like a page."""
    holder = QWidget()
    holder.setObjectName("ShotHolder")
    holder.setStyleSheet(f"QWidget#ShotHolder {{ background: {design.colour('bg_canvas')}; }}")
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(widget)
    holder.resize(width, height)
    holder.show()
    return holder


def shots(mode: str = "light") -> dict[str, QWidget]:
    """Build every component at the mockup's width, in one mode."""
    strip = KpiStrip(MEASURES, mode)
    band = FilterChipBar(CHIPS, mode)
    band.resize(CONTENT_W, design.metric("table_filter_row_h") + design.space("1_5"))
    table = DataTable(COLUMNS, list(ROWS), mode)
    table.set_total(
        {"debit": 11479303.75, "credit": 29787045.00, "balance": 18307741.25, "pct": 100.0}
    )
    table.sort_by(5)
    strip_height = design.metric("kpi_strip_h")
    band_height = design.metric("table_filter_row_h") + design.space("1_5")
    table_height = (
        design.metric("table_header_h")
        + design.metric("table_row_h") * len(ROWS)
        + design.metric("table_total_row_h")
        + design.metric("table_footer_h")
    )
    badges = QWidget()
    badge_row = QHBoxLayout(badges)
    badge_row.setContentsMargins(
        design.space("2"), design.space("1"), design.space("2"), design.space("1")
    )
    badge_row.setSpacing(design.space("2"))
    for state in STATES:
        badge_row.addWidget(StatusBadge(state, mode))
    badge_row.addStretch(1)
    return {
        "kpi_strip": _frame(strip, strip_height),
        "filter_bar": _frame(band, band_height),
        "data_table": _frame(table, table_height, TABLE_W),
        "status_badges": _frame(badges, design.metric("table_header_h")),
    }


def capture(out: Path) -> list[Path]:
    """Grab every component in both modes and return what was written."""
    app = _app()
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for mode in design.MODES:
        b_theme.apply(app, mode)
        for name, widget in shots(mode).items():
            app.processEvents()
            path = out / f"{name}-{mode}.png"
            widget.grab().save(str(path))
            written.append(path)
    return written


def main() -> None:
    """Write the shots where the caller asked for them."""
    parser = argparse.ArgumentParser(description="render the component library")
    parser.add_argument("--out", default="/tmp/component-shots")  # noqa: S108 - a scratch default
    written = capture(Path(parser.parse_args().out))
    for path in written:
        print(path)  # noqa: T201 - a command-line tool prints its results


if __name__ == "__main__":
    main()
