"""Article 27 as amended by law 17 of 2015: the 30% is on request, not automatic.

The 2005 text of article 27 said the 30% "shall be deducted". From 13 March 2015
law 17 of 2015 replaced it: the deduction is made «يجوز بناء على طلب الممول» and
where no request is filed «تطبق نسب الإهلاك الواردة بالمادتين (٢٥، ٢٦)».

A program that deducts it unconditionally hands a client a deduction they did not
ask for, and lowers the base they are taxed on. So the default here is no
deduction, and the pack keeps both texts: the one in force and the one it
replaced, so a reviewer can see what changed and when.
"""

from __future__ import annotations

import inspect
from decimal import Decimal
from pathlib import Path

from omni.fiscal.depreciation import accounting_pack, depreciate, machinery_deduction

ROOT = Path(__file__).resolve().parents[1]


class TestTheDefaultIsNoDeduction:
    """Silence is not a request."""

    def test_no_request_means_no_deduction_and_the_full_cost_as_base(self) -> None:
        """Articles 25 and 26 then charge on the whole cost."""
        deduction, base = machinery_deduction("1000000")
        assert deduction == Decimal("0.00")
        assert base == Decimal("1000000")

    def test_the_default_argument_is_false(self) -> None:
        """A caller that says nothing gets the law's default, not a generous one."""
        assert inspect.signature(machinery_deduction).parameters["requested"].default is False

    def test_the_cost_still_depreciates_at_article_25_rates(self) -> None:
        """With no request, the base goes through the ordinary rates."""
        _deduction, base = machinery_deduction("100000")
        assert depreciate("depreciation_other_assets", base).amount == Decimal("25000.00")


class TestTheRequestedDeduction:
    """When a request was filed, the 30% comes off before the base is computed."""

    def test_thirty_percent_off_and_the_rest_is_the_base(self) -> None:
        """The same arithmetic the pack carries, now behind the request."""
        deduction, base = machinery_deduction("1000000", requested=True)
        assert deduction == Decimal("300000.00")
        assert base == Decimal("700000.00")


class TestThePackKeepsBothTexts:
    """A reviewer has to see what changed, when, and on whose authority."""

    def test_the_amendment_is_recorded_with_its_instrument_and_date(self) -> None:
        """Law 17 of 2015, in force from 13 March 2015, and the requirement it added."""
        pack = accounting_pack()
        entry = next(
            rate for rate in pack.raw["rates"] if rate["kind"] == "production_machinery_deduction"
        )
        amended = entry["amended_by"]
        assert "17" in amended["instrument_ar"]
        assert amended["in_force_from"] == "2015-03-13"
        assert amended["requested_required"] is True
        assert amended["primary_text_obtained"] is False

    def test_the_previous_text_is_kept_and_sourced(self) -> None:
        """The 2005 wording is not deleted: it is what every earlier period rests on."""
        pack = accounting_pack()
        entry = next(
            rate for rate in pack.raw["rates"] if rate["kind"] == "production_machinery_deduction"
        )
        amended = entry["amended_by"]
        assert "تخصم نسبة" in amended["previous_text_ar"]
        assert amended["previous_source_id"] in pack.sources
        assert amended["source_id"] in pack.sources

    def test_the_open_item_says_the_primary_text_is_not_stored(self) -> None:
        """The secondary source is named as secondary, and the gap is written down."""
        pack = accounting_pack()
        items = [
            item for item in pack.raw["unsourced_items"] if "الأولي للقانون 17" in item["item_ar"]
        ]
        assert len(items) == 1
        assert "لم يُنزَّل" in items[0]["status"]
        assert "ثانوي" in items[0]["status"]

    def test_the_arabic_text_of_the_law_is_stored_and_named(self) -> None:
        """Articles 25 and 26 were compared with the Arabic text; its file is in the tree."""
        pack = accounting_pack()
        source = pack.sources["eg-income-tax-law-91-2005-ar"]
        assert (ROOT / source["local_file"]).is_file()
        assert "25" in source["citation"]
        assert "26" in source["citation"]
