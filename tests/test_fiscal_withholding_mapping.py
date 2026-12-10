"""Tests for withholding checks and account mapping."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.mapping import UNMAPPED, map_accounts, normalise
from omni.fiscal.withholding import WithholdingError, check, compute, load_rules


def _rules() -> dict:
    return load_rules(
        known={"خدمات", "توريدات"},
        raw=[
            {
                "payment_type": "خدمات",
                "rate": "0.03",
                "source_id": "test-pack",
                "citation": "بند تجريبي",
            },
            {
                "payment_type": "توريدات",
                "rate": "0.01",
                "source_id": "test-pack",
                "citation": "بند تجريبي",
                "threshold": "5000",
            },
        ],
    )


class TestWithholding:
    """The rate comes from the rule set, and an unverified rule says so."""

    def test_known_amount(self) -> None:
        """10,000 at 3% is 300.00."""
        assert compute("10000.00", _rules()["خدمات"]) == Decimal("300.00")

    def test_threshold_is_computed_zero(self) -> None:
        """1,000 against a 5,000 threshold gives a computed zero."""
        assert compute("1000.00", _rules()["توريدات"]) == Decimal("0")

    def test_above_threshold(self) -> None:
        """6,000 above the threshold gives 60.00 at 1%."""
        assert compute("6000.00", _rules()["توريدات"]) == Decimal("60.00")

    def test_unverified_rule_is_marked(self) -> None:
        """A rule whose source is unchecked carries the لم يُختبر marker."""
        payload = check("10000.00", "300.00", _rules()["خدمات"])
        assert payload["verdict"] == "مطابق"
        assert payload["rule_status_ar"].startswith("لم يُختبر")

    def test_difference_is_reported(self) -> None:
        """A recorded 250.00 against 300.00 is a real difference of -50.00."""
        payload = check("10000.00", "250.00", _rules()["خدمات"])
        assert payload["verdict"] == "فرق حقيقي"
        assert payload["difference"] == "-50.00"

    def test_negative_amount_is_refused(self) -> None:
        """A negative base cannot be withheld from."""
        with pytest.raises(WithholdingError, match="negative"):
            compute("-1", _rules()["خدمات"])

    def test_rule_without_source_is_refused(self) -> None:
        """A rate with no source is refused at load."""
        with pytest.raises(WithholdingError, match="no source_id"):
            load_rules([{"payment_type": "services", "rate": "0.1"}])

    def test_duplicate_payment_type_is_refused(self) -> None:
        """Two rules for one payment type is a defect."""
        with pytest.raises(WithholdingError, match="duplicate payment_type"):
            load_rules(
                [
                    {"payment_type": "services", "rate": "0.1", "source_id": "s"},
                    {"payment_type": "services", "rate": "0.2", "source_id": "s"},
                ]
            )


def _targets() -> list[dict]:
    return [
        {"target": "الإيرادات", "code": "4000", "names": ["إيرادات النشاط", "ايرادات"]},
        {"target": "المصروفات", "code": "5000", "names": ["مصروفات"]},
    ]


class TestMapping:
    """Code first, then name, then tokens, and ambiguity is reported as such."""

    def test_code_match(self) -> None:
        """Account 4000 maps by its code."""
        report = map_accounts([{"code": "4000", "name": "أي اسم"}], _targets())
        assert report["accounts"][0]["method"] == "code"
        assert report["accounts"][0]["target"] == "الإيرادات"

    def test_name_match_folds_alef(self) -> None:
        """الايرادات matches إيرادات after folding the alef."""
        report = map_accounts([{"code": "9999", "name": "الايرادات"}], _targets())
        assert report["accounts"][0]["method"] == "name"
        assert report["accounts"][0]["target"] == "الإيرادات"

    def test_token_match(self) -> None:
        """مصروفات عمومية maps to المصروفات by token overlap."""
        report = map_accounts([{"code": "9999", "name": "مصروفات عمومية"}], _targets())
        assert report["accounts"][0]["target"] == "المصروفات"

    def test_unmatched_stays_unmapped(self) -> None:
        """An account no target matches is reported as غير محدد."""
        report = map_accounts([{"code": "9999", "name": "حساب غريب"}], _targets())
        assert report["accounts"][0]["target"] == UNMAPPED
        assert report["unmapped"] == 1

    def test_normalise_folds_forms(self) -> None:
        """Normalising folds alef, ta marbuta and diacritics."""
        assert normalise("الإِيرَادَات") == normalise("الايرادات")

    def test_empty_targets_refused(self) -> None:
        """Mapping onto nothing is refused."""
        with pytest.raises(ValueError, match="no target accounts"):
            map_accounts([{"code": "1", "name": "x"}], [])
