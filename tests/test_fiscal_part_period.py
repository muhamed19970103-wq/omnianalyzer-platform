"""ACC-01: a part-period asset, computed from the stored rule instead of guessed.

Article 25 of the Income Tax Law 91 of 2005 says each rate applies "for each tax
period" and stops there, so the engine used to refuse an asset held part of a
period. The rule is in the law's Executive Regulations (MoF decree 991 of 2005),
article 34 item 1 paragraph (c): the period's depreciation is computed on each
group's balance **without regard to the period its assets were used**, and the
remaining balance is carried into the next period as the base.

The tests hold three things: the number for a November purchase is the full
period's rate, a pack without the rule refuses instead of apportioning, and no
function here accepts a number of months to spread the charge over.
"""

from __future__ import annotations

import inspect
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from omni.fiscal.depreciation import (
    AccountingPackError,
    accounting_pack,
    depreciate,
    depreciate_group,
    part_period_rule,
)
from omni.fiscal.packs import load_pack

ROOT = Path(__file__).resolve().parents[1]
PACK_FILE = ROOT / "config/packs/accounting-eg-2026.json"
DAY = date(2026, 6, 1)


class TestTheStoredRule:
    """The rule is in the pack, with its own source, and it says what it says."""

    def test_the_rule_is_none_and_cites_a_stored_source(self) -> None:
        """`none` means no apportionment, and the source behind it is in the pack."""
        pack = accounting_pack()
        rule = part_period_rule(pack, on_date=DAY)
        assert rule["kind"] == "none"
        assert rule["source_id"] in pack.sources
        assert "دون النظر إلى مدة استخدام" in rule["citation"]

    def test_the_stored_source_is_the_executive_regulations(self) -> None:
        """The number rests on article 34/1/c of decree 991 of 2005, not on a guess."""
        pack = accounting_pack()
        source = pack.sources["eg-income-exec-regs-991-2005"]
        assert "34" in source["citation"]
        assert (ROOT / source["local_file"]).is_file()


class TestTheNumber:
    """A full period's rate, on the group's balance, whatever month the asset arrived."""

    def test_a_november_purchase_takes_the_full_period_rate(self) -> None:
        """The law looks at the balance, not at the calendar."""
        result = depreciate_group(
            "depreciation_other_assets", opening="0", additions="100000", on_date=DAY
        )
        assert result.amount == Decimal("25000.00")
        assert result.amount == depreciate("depreciation_other_assets", "100000").amount

    def test_a_disposal_reduces_the_base_and_not_the_rate(self) -> None:
        """Article 34 item 1: disposals come off the balance, the rate stays."""
        result = depreciate_group(
            "depreciation_other_assets",
            opening="100000",
            additions="0",
            proceeds="20000",
            on_date=DAY,
        )
        assert result.amount == Decimal("20000.00")

    def test_additions_and_disposals_in_one_period(self) -> None:
        """Opening plus purchases less disposals, then the period's rate."""
        result = depreciate_group(
            "depreciation_computers_it_software_storage",
            opening="50000",
            additions="30000",
            proceeds="10000",
            on_date=DAY,
        )
        assert result.amount == Decimal("35000.00")

    def test_a_group_at_or_under_the_limit_is_deducted_in_full(self) -> None:
        """The limit is on the balance, and it charges the whole thing in the period."""
        result = depreciate_group("depreciation_other_assets", opening="10000", on_date=DAY)
        assert result.amount == Decimal("10000.00")
        assert result.fully_deducted is True

    def test_a_negative_balance_is_refused_by_name(self) -> None:
        """Article 26 sends a negative base to profit; it is not depreciated here."""
        with pytest.raises(AccountingPackError, match="negative"):
            depreciate_group(
                "depreciation_other_assets", opening="1000", proceeds="5000", on_date=DAY
            )


class TestNoApportionmentCanBeAskedFor:
    """The gap is closed by a rule, not by an argument somebody passes in."""

    @pytest.mark.parametrize("name", ["depreciate", "depreciate_group"])
    def test_no_function_takes_a_number_of_months(self, name: str) -> None:
        """A months parameter would be the apportionment the law does not describe."""
        parameters = set(inspect.signature(globals()[name]).parameters)
        assert not {"months", "months_used", "days", "fraction", "partial"} & parameters


class TestAPackWithoutTheRule:
    """A pack that stores no rule refuses, and names itself."""

    def test_the_refusal_names_the_pack(self, tmp_path: Path) -> None:
        """Absence of a rule is not permission to spread the charge over months."""
        raw: dict[str, Any] = json.loads(PACK_FILE.read_text(encoding="utf-8"))
        raw.pop("part_period")
        path = tmp_path / "accounting-eg-2026.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        pack = load_pack(path)
        with pytest.raises(AccountingPackError, match="no part_period rule"):
            part_period_rule(pack, on_date=DAY)
        with pytest.raises(AccountingPackError, match="no part_period rule"):
            depreciate_group("depreciation_other_assets", additions="100000", pack=pack)

    def test_a_rule_outside_its_window_is_refused(self, tmp_path: Path) -> None:
        """A rule that does not cover the day in question is not applied to it."""
        raw: dict[str, Any] = json.loads(PACK_FILE.read_text(encoding="utf-8"))
        raw["part_period"][0]["from"] = "2030-01-01"
        path = tmp_path / "accounting-eg-2026.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        pack = load_pack(path)
        with pytest.raises(AccountingPackError, match="in force on"):
            part_period_rule(pack, on_date=DAY)

    def test_a_rule_citing_a_source_the_pack_lacks_is_refused(self, tmp_path: Path) -> None:
        """A rule with no stored evidence behind it is not a rule."""
        raw: dict[str, Any] = json.loads(PACK_FILE.read_text(encoding="utf-8"))
        raw["part_period"][0]["source_id"] = "not-in-this-pack"
        path = tmp_path / "accounting-eg-2026.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        pack = load_pack(path)
        with pytest.raises(AccountingPackError, match="does not carry"):
            part_period_rule(pack, on_date=DAY)
