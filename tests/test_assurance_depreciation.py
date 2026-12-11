"""Depreciation checks: the schedule adds up, and the register is compared with it.

Every test here is about a number an accountant would otherwise recompute by hand: the monthly
charge, the last period's residue, and the difference between what the register booked and what
the schedule says.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.assurance.depreciation import (
    DECLINING_BALANCE,
    Asset,
    check_depreciation,
    declining_schedule,
    expected_charge,
    months_elapsed,
    schedule,
    straight_line_charge,
)
from omni.core.exceptions import OmniError

PERIOD_END = date(2026, 12, 31)


def asset(**overrides: object) -> Asset:
    values: dict[str, object] = {
        "asset_id": "A-1",
        "cost": Decimal("12000"),
        "useful_life_months": 12,
        "acquired_on": date(2026, 1, 15),
        "salvage": Decimal("0"),
    }
    values.update(overrides)
    return Asset(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("cost", "salvage", "life"),
    [
        ("12000", "0", 12),
        ("1000", "0", 3),
        ("100", "0", 7),
        ("12345.67", "2345.67", 11),
        ("999.99", "0.01", 13),
    ],
)
def test_the_schedule_adds_up_to_the_depreciable_amount_exactly(
    cost: str, salvage: str, life: int
) -> None:
    line = asset(cost=Decimal(cost), salvage=Decimal(salvage), useful_life_months=life)

    periods = schedule(line)

    assert len(periods) == life
    assert sum(periods, Decimal("0")) == Decimal(cost) - Decimal(salvage)
    assert all(period == periods[0] for period in periods[:-1])


def test_the_last_period_absorbs_the_rounding_residue() -> None:
    line = asset(cost=Decimal("100"), useful_life_months=3)

    periods = schedule(line)

    assert periods[0] == Decimal("33.33")
    assert periods[-1] == Decimal("33.34")
    assert sum(periods, Decimal("0")) == Decimal("100")


def test_the_charge_is_the_monthly_amount_until_the_last_period() -> None:
    line = asset(cost=Decimal("100"), useful_life_months=3, acquired_on=date(2026, 1, 1))

    assert expected_charge(line, date(2026, 2, 28)) == Decimal("33.33")
    assert expected_charge(line, date(2026, 3, 31)) == Decimal("33.33")
    assert expected_charge(line, date(2026, 4, 30)) == Decimal("33.34")
    assert expected_charge(line, date(2026, 5, 31)) == Decimal("0.00")


def test_the_acquisition_month_is_month_zero() -> None:
    line = asset(acquired_on=date(2026, 1, 15))

    assert months_elapsed(line, date(2026, 1, 31)) == 0
    assert months_elapsed(line, date(2026, 2, 1)) == 1
    assert months_elapsed(line, date(2025, 12, 31)) == 0


def test_a_register_that_agrees_with_the_schedule_is_clean() -> None:
    line = asset(cost=Decimal("1200"), useful_life_months=12, booked_charge=Decimal("100"))

    report = check_depreciation([line], period_end=PERIOD_END)

    assert report.clean
    assert report.checked == 1
    assert report.total_difference == Decimal("0.00")


def test_a_wrong_charge_is_reported_with_the_difference() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=24,
        acquired_on=date(2026, 1, 1),
        accumulated=Decimal("500"),
        booked_charge=Decimal("45"),
    )

    report = check_depreciation([line], period_end=PERIOD_END)

    [finding] = report.findings
    assert finding.rule_id == "DEPRECIATION_SCHEDULE_MISMATCH"
    assert finding.expected == Decimal("50.00")
    assert finding.booked == Decimal("45.00")
    assert finding.difference == Decimal("-5.00")
    assert report.total_difference == Decimal("5.00")


def test_a_charge_inside_the_tolerance_is_not_reported() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=24,
        acquired_on=date(2026, 1, 1),
        accumulated=Decimal("500"),
        booked_charge=Decimal("50.01"),
    )

    report = check_depreciation([line], period_end=PERIOD_END, tolerance=Decimal("0.01"))

    assert report.clean


def test_depreciating_past_the_cost_is_an_error() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=12,
        acquired_on=date(2025, 1, 1),
        accumulated=Decimal("1200"),
        booked_charge=Decimal("100"),
    )

    report = check_depreciation([line], period_end=PERIOD_END)

    [finding] = report.findings
    assert finding.rule_id == "DEPRECIATION_OVER_COST"
    assert finding.difference == Decimal("100.00")


def test_charging_after_the_end_of_the_life_is_reported() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=12,
        acquired_on=date(2024, 1, 1),
        accumulated=Decimal("1200"),
        booked_charge=Decimal("0"),
    )
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=12,
        acquired_on=date(2024, 1, 1),
        accumulated=Decimal("1150"),
        booked_charge=Decimal("50"),
    )

    report = check_depreciation([line], period_end=PERIOD_END)

    [finding] = report.findings
    assert finding.rule_id == "DEPRECIATION_PAST_LIFE"
    assert finding.expected == Decimal("0.00")
    assert finding.booked == Decimal("50.00")


def test_a_missing_charge_is_reported_with_the_expected_amount() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=12,
        acquired_on=date(2026, 1, 1),
        booked_charge=Decimal("0"),
    )

    report = check_depreciation([line], period_end=PERIOD_END)

    [finding] = report.findings
    assert finding.rule_id == "DEPRECIATION_MISSING_CHARGE"
    assert finding.expected == Decimal("100.00")
    assert finding.difference == Decimal("100.00")


def test_a_negative_charge_is_an_error() -> None:
    line = asset(booked_charge=Decimal("-5"))

    report = check_depreciation([line], period_end=PERIOD_END)

    [finding] = report.findings
    assert finding.rule_id == "DEPRECIATION_NEGATIVE_CHARGE"
    assert finding.severity == "خطأ"


def test_declining_balance_charges_the_rate_on_the_carrying_amount() -> None:
    line = asset(
        cost=Decimal("1000"),
        useful_life_months=60,
        acquired_on=date(2026, 1, 1),
        method=DECLINING_BALANCE,
        rate=Decimal("0.10"),
        accumulated=Decimal("200"),
        booked_charge=Decimal("80"),
    )

    assert expected_charge(line, PERIOD_END) == Decimal("80.00")
    assert check_depreciation([line], period_end=PERIOD_END).clean


def test_declining_balance_without_a_rate_is_refused() -> None:
    line = asset(method=DECLINING_BALANCE, acquired_on=date(2026, 1, 1))

    with pytest.raises(OmniError) as raised:
        expected_charge(line, PERIOD_END)

    assert raised.value.code == "OMNI-ASS-003"


def test_an_unknown_method_is_refused() -> None:
    line = asset(method="sum_of_digits", acquired_on=date(2026, 1, 1))

    with pytest.raises(OmniError) as raised:
        expected_charge(line, PERIOD_END)

    assert raised.value.code == "OMNI-ASS-004"


def test_a_life_of_zero_months_is_refused() -> None:
    line = asset(useful_life_months=0)

    with pytest.raises(OmniError) as raised:
        straight_line_charge(line)

    assert raised.value.code == "OMNI-ASS-002"


def test_the_report_serialises_without_losing_the_piastres() -> None:
    line = asset(
        cost=Decimal("1200"),
        useful_life_months=24,
        acquired_on=date(2026, 1, 1),
        accumulated=Decimal("500"),
        booked_charge=Decimal("45"),
    )

    payload = json.loads(json.dumps(check_depreciation([line], period_end=PERIOD_END).to_dict()))

    assert payload["findings"][0]["difference"] == "-5.00"
    assert payload["total_difference"] == "5.00"


def _register_xlsx(folder: Path, headers: list[str], rows: list[list[object]]) -> Path:
    """Write a real .xlsx register, the way the accountant keeps it."""
    import openpyxl  # noqa: PLC0415 - only this test needs to write a workbook

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    path = folder / "register.xlsx"
    workbook.save(path)
    return path


def test_a_real_xlsx_register_is_read_and_checked(tmp_path: Path) -> None:
    from omni.assurance.depreciation import register_from_table  # noqa: PLC0415
    from omni.ingest import ingest  # noqa: PLC0415

    path = _register_xlsx(
        tmp_path,
        ["asset_id", "cost", "useful_life_months", "acquired_on", "accumulated", "booked_charge"],
        [
            ["A-1", 1200, 24, "2026-01-01", 500, 50],
            ["A-2", 2400, 24, "2026-01-01", 500, 45],
            ["A-3", 600, 12, "2026-01-01", 0, 0],
        ],
    )
    result = ingest(path)
    [table] = result.tables

    assets = register_from_table(table.table)
    report = check_depreciation(assets, period_end=PERIOD_END)

    assert [asset.asset_id for asset in assets] == ["A-1", "A-2", "A-3"]
    assert assets[0].acquired_on == date(2026, 1, 1)
    rules = {finding.asset_id: finding.rule_id for finding in report.findings}
    assert "A-1" not in rules  # booked 50 against an expected 50: nothing to report
    assert rules["A-2"] == "DEPRECIATION_SCHEDULE_MISMATCH"
    assert rules["A-3"] == "DEPRECIATION_MISSING_CHARGE"
    assert report.total_difference == Decimal("55.00")  # 5.00 on A-2 plus 50.00 missing on A-3


def test_an_arabic_header_register_is_read_too(tmp_path: Path) -> None:
    from omni.assurance.depreciation import register_from_table  # noqa: PLC0415
    from omni.ingest import ingest  # noqa: PLC0415

    path = _register_xlsx(
        tmp_path,
        ["كود الأصل", "التكلفة", "العمر بالأشهر", "تاريخ الشراء", "إهلاك الشهر"],
        [["A-9", 1200, 24, "2026-01-01", 45]],
    )

    assets = register_from_table(ingest(path).tables[0].table)

    assert [asset.asset_id for asset in assets] == ["A-9"]
    assert assets[0].booked_charge == Decimal("45")


def test_a_register_missing_a_required_column_is_refused_with_the_headers_found(
    tmp_path: Path,
) -> None:
    from omni.assurance.depreciation import register_from_table  # noqa: PLC0415
    from omni.ingest import ingest  # noqa: PLC0415

    path = _register_xlsx(tmp_path, ["asset_id", "cost"], [["A-1", 1200]])

    with pytest.raises(OmniError) as raised:
        register_from_table(ingest(path).tables[0].table)

    assert raised.value.code == "OMNI-ASS-006"
    assert set(raised.value.context["missing"]) == {"useful_life_months", "acquired_on"}


def test_a_declining_balance_schedule_adds_up_to_the_depreciable_amount() -> None:
    line = asset(
        cost=Decimal("1000"),
        useful_life_months=60,
        acquired_on=date(2026, 1, 1),
        method=DECLINING_BALANCE,
        rate=Decimal("0.10"),
    )

    periods = declining_schedule(line)

    assert sum(periods, Decimal("0")) == Decimal("1000.00")
    assert periods[0] == Decimal("100.00")
    assert periods[1] == Decimal("90.00")
    assert len(periods) <= 60


def test_a_declining_balance_schedule_stops_at_the_salvage_value() -> None:
    line = asset(
        cost=Decimal("1000"),
        salvage=Decimal("900"),
        useful_life_months=60,
        acquired_on=date(2026, 1, 1),
        method=DECLINING_BALANCE,
        rate=Decimal("0.10"),
    )

    periods = declining_schedule(line)

    assert sum(periods, Decimal("0")) == Decimal("100.00")
    assert max(periods) <= Decimal("100.00")


def test_a_declining_rate_outside_zero_and_one_is_refused() -> None:
    line = asset(method=DECLINING_BALANCE, rate=Decimal("1.5"))

    with pytest.raises(OmniError) as raised:
        declining_schedule(line)

    assert raised.value.code == "OMNI-ASS-005"


def test_an_annual_register_rate_is_charged_a_month_at_a_time() -> None:
    """٢٥٪ سنوي على 120,000 معناها 2,500 في الشهر، مش 30,000.

    السجل بيكتب النسبة سنوية، والجدول بيتحرك بالشهر. قراءة النسبة كأنها شهرية
    كانت بتطلع 30,000 في الشهر، وتحذّر «الإهلاك مخالف للجدول» على أصل سليم.
    """
    line = asset(
        cost=Decimal("120000"),
        useful_life_months=60,
        method=DECLINING_BALANCE,
        rate=Decimal("0.25"),
        rate_is_annual=True,
    )

    assert expected_charge(line, date(2026, 2, 28)) == Decimal("2500.00")
    assert declining_schedule(line)[0] == Decimal("2500.00")


def test_a_monthly_rate_built_in_code_keeps_its_meaning() -> None:
    """اللي بيبني `Asset` بنفسه بيقول شهري، والرقم ما بيتغيّرش تحته."""
    line = asset(
        cost=Decimal("100000"),
        useful_life_months=24,
        method=DECLINING_BALANCE,
        rate=Decimal("0.10"),
    )

    assert expected_charge(line, date(2026, 2, 28)) == Decimal("10000.00")


def test_a_register_written_as_a_percentage_is_read_as_a_fraction() -> None:
    """السجل بيكتب «25%» أو «25» — الاتنين ربع، مش خمسة وعشرين."""
    from omni.assurance.depreciation import _rate

    assert _rate("25%") == Decimal("0.25")
    assert _rate(25) == Decimal("0.25")
    assert _rate("0.25") == Decimal("0.25")
