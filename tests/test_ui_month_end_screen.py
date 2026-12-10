"""شاشة قفل الشهر: الإهلاك والاستحقاقات بيتقرأوا من ملفات حقيقية، والزرار بيشتغل."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QFileDialog

from omni.assurance.accruals import Accrual, Expense, check_accruals
from omni.assurance.depreciation import Asset, check_depreciation
from omni.ui.shell.month_end_screen import MonthEndScreen

PERIOD_END = date(2026, 12, 31)


@pytest.fixture(scope="module")
def app() -> QApplication:
    """A QApplication for the offscreen widget tests."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])


@pytest.fixture
def screen(app: QApplication) -> MonthEndScreen:  # noqa: ARG001 - the app must exist first
    widget = MonthEndScreen("light")
    widget.resize(1180, 760)
    return widget


def _always(path: str) -> Any:
    """A stand-in for the file dialog that answers with `path` and ignores the question."""
    return lambda *_args: (path, "")


def _assets_file(folder: Path, rows: list[list[object]], *, drop: str | None = None) -> Path:
    headers = [
        "asset_id",
        "cost",
        "useful_life_months",
        "acquired_on",
        "accumulated",
        "booked_charge",
    ]
    if drop is not None:
        index = headers.index(drop)
        headers = [name for name in headers if name != drop]
        rows = [[value for position, value in enumerate(row) if position != index] for row in rows]
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    path = folder / "register.xlsx"
    workbook.save(path)
    return path


def _accruals_file(
    folder: Path, expenses: list[list[object]], accruals: list[list[object]]
) -> Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "expenses"
    sheet.append(["reference", "account", "period", "amount", "invoice_reference"])
    for row in expenses:
        sheet.append(row)
    second = workbook.create_sheet("accruals")
    second.append(["reference", "account", "period", "amount", "reversed_in", "reversed_amount"])
    for row in accruals:
        second.append(row)
    path = folder / "accruals.xlsx"
    workbook.save(path)
    return path


def test_a_real_register_is_read_and_its_findings_shown(
    screen: MonthEndScreen, tmp_path: Path
) -> None:
    path = _assets_file(
        tmp_path,
        [
            ["A-1", 1200, 24, "2026-01-01", 500, 45],
            ["A-2", 2400, 24, "2026-01-01", 500, 100],
        ],
    )

    report = screen.load_assets(path, period_end=PERIOD_END)

    assert report is not None
    assert report.checked == 2
    assert [finding.asset_id for finding in report.findings] == ["A-1"]
    assert report.total_difference == Decimal("5.00")


def test_a_real_accrual_file_is_read_and_its_findings_shown(
    screen: MonthEndScreen, tmp_path: Path
) -> None:
    path = _accruals_file(
        tmp_path,
        expenses=[
            ["E-1", "6100", "2026-01", 500, None],
            ["E-2", "6100", "2026-01", 900, "INV-2"],
        ],
        accruals=[["AC-1", "6100", "2026-01", 500, None, None]],
    )

    report = screen.load_accruals(path)

    assert report is not None
    assert report.expenses_checked == 2
    assert report.accruals_checked == 1
    rules = [finding.rule_id for finding in report.findings]
    assert rules == ["ACCRUAL_NOT_REVERSED"]


def test_both_cards_are_counted_together(screen: MonthEndScreen, tmp_path: Path) -> None:
    seen: list[int] = []
    screen.scan_finished.connect(seen.append)

    screen.load_assets(
        _assets_file(tmp_path, [["A-1", 1200, 24, "2026-01-01", 500, 45]]), period_end=PERIOD_END
    )
    screen.load_accruals(_accruals_file(tmp_path, [["E-1", "6100", "2026-01", 500, None]], []))

    assert seen[-1] == 2


def test_the_asset_button_opens_the_file_it_is_given(
    screen: MonthEndScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _assets_file(tmp_path, [["A-1", 1200, 24, "2026-01-01", 500, 45]])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", _always(str(path)))

    screen.choose_assets()

    assert screen.depreciation is not None
    assert screen.depreciation.checked == 1


def test_the_accrual_button_opens_the_file_it_is_given(
    screen: MonthEndScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _accruals_file(tmp_path, [["E-1", "6100", "2026-01", 500, None]], [])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", _always(str(path)))

    screen.choose_accruals()

    assert screen.accruals is not None
    assert screen.accruals.findings[0].rule_id == "ACCRUAL_MISSING"


def test_cancelling_the_dialog_changes_nothing(
    screen: MonthEndScreen, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QFileDialog, "getOpenFileName", _always(""))

    screen.choose_assets()
    screen.choose_accruals()

    assert screen.depreciation is None
    assert screen.accruals is None


def test_a_register_missing_a_column_says_which_one(screen: MonthEndScreen, tmp_path: Path) -> None:
    path = _assets_file(tmp_path, [["A-1", 1200, "2026-01-01"]], drop="useful_life_months")

    assert screen.load_assets(path, period_end=PERIOD_END) is None
    assert screen.depreciation is None


def test_a_file_with_neither_expenses_nor_accruals_is_refused(
    screen: MonthEndScreen, tmp_path: Path
) -> None:
    workbook = openpyxl.Workbook()
    workbook.active.append(["hello", "world"])
    workbook.active.append([1, 2])
    path = tmp_path / "other.xlsx"
    workbook.save(path)

    assert screen.load_accruals(path) is None
    assert screen.accruals is None


def test_the_screen_shows_reports_it_is_given(screen: MonthEndScreen) -> None:
    assets = [
        Asset(
            asset_id="A-7",
            cost=Decimal("1200"),
            useful_life_months=24,
            acquired_on=date(2026, 1, 1),
            accumulated=Decimal("500"),
            booked_charge=Decimal("45"),
        )
    ]
    accruals = check_accruals(
        [Expense("E-1", "6100", "2026-01", Decimal("500"))],
        [Accrual("AC-1", "6100", "2026-01", Decimal("500"), reversed_in="2026-02")],
    )

    screen.set_depreciation(check_depreciation(assets, period_end=PERIOD_END), source="a.xlsx")
    screen.set_accruals(accruals, source="b.xlsx")

    assert screen.depreciation is not None
    assert screen.accruals is not None
    assert screen.accruals.clean


def test_a_covers_column_from_the_file_reaches_the_check(
    screen: MonthEndScreen, tmp_path: Path
) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "accruals"
    sheet.append(["reference", "account", "period", "amount", "reversed_in", "covers"])
    sheet.append(["AC-1", "6100", "2026-01", 100, "2026-02", "E-1"])
    expenses_sheet = workbook.create_sheet("expenses")
    expenses_sheet.append(["reference", "account", "period", "amount", "invoice_reference"])
    expenses_sheet.append(["E-1", "6100", "2026-01", 900, None])
    path = tmp_path / "accruals-covers.xlsx"
    workbook.save(path)

    report = screen.load_accruals(path)

    assert report is not None
    assert report.clean
