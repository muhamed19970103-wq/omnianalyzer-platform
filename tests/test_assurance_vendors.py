"""Duplicate vendors, related-party indicators and segregation of duties."""

from __future__ import annotations

import pytest

from omni.assurance.sod import DEFAULT_CONFLICTS, DEFAULT_ROLES, UNDETERMINED, check_sod, map_role
from omni.assurance.vendors import Vendor, duplicate_vendors, related_party_indicators


class TestDuplicateVendors:
    """Two records for one supplier are joined with evidence."""

    def test_a_shared_bank_account_is_enough(self) -> None:
        """Different names with one bank account are one supplier."""
        vendors = [
            Vendor("V1", "شركة النور", iban="EG380019000500000000263180002"),
            Vendor("V2", "النور للتجارة", iban="EG38 0019 0005 0000 0000 2631 80002"),
        ]
        matches = duplicate_vendors(vendors)
        assert len(matches) == 1
        assert "same bank account" in matches[0].evidence

    def test_a_similar_name_is_enough(self) -> None:
        """A spelling difference inside the threshold joins the records."""
        vendors = [Vendor("V1", "Ahmed Shedeed"), Vendor("V2", "Ahmed Shadeed")]
        matches = duplicate_vendors(vendors)
        assert matches
        assert matches[0].score >= 0.92

    def test_different_vendors_are_not_joined(self) -> None:
        """Two unrelated records produce nothing."""
        vendors = [Vendor("V1", "شركة النور"), Vendor("V2", "مصنع الحديد")]
        assert duplicate_vendors(vendors) == []

    def test_the_threshold_can_be_raised(self) -> None:
        """A higher threshold rejects a name that the default accepts."""
        vendors = [Vendor("V1", "Ahmed Shedeed"), Vendor("V2", "Ahmed Shadeed")]
        assert duplicate_vendors(vendors, name_threshold=0.999) == []

    def test_the_evidence_is_reported_with_the_score(self) -> None:
        """The dict form carries the evidence list."""
        vendors = [Vendor("V1", "شركة النور"), Vendor("V2", "شركة النور")]
        payload = duplicate_vendors(vendors)[0].to_dict()
        assert payload["evidence"]
        assert payload["score"] == pytest.approx(1.0)


class TestRelatedParties:
    """Shared identifiers between a vendor and a person are indicators."""

    def test_a_shared_bank_account_is_an_indicator(self) -> None:
        """The vendor and the employee share an account."""
        vendors = [Vendor("V1", "شركة النور", iban="EG380019000500000000263180002")]
        people = [Vendor("E1", "محمد حسنين", iban="EG380019000500000000263180002")]
        indicators = related_party_indicators(vendors, people)
        assert len(indicators) == 1
        assert indicators[0].field_name == "iban"

    def test_a_similar_name_alone_is_not_an_indicator(self) -> None:
        """A name that looks alike is not evidence of a relationship."""
        vendors = [Vendor("V1", "محمد حسنين")]
        people = [Vendor("E1", "محمد حسنين")]
        assert related_party_indicators(vendors, people) == []

    def test_a_shared_phone_is_an_indicator(self) -> None:
        """The same phone number on both records."""
        vendors = [Vendor("V1", "شركة", phone="0100 123 4567")]
        people = [Vendor("E1", "شخص", phone="01001234567")]
        assert related_party_indicators(vendors, people)[0].field_name == "phone"


class TestSod:
    """The declared matrix finds one person holding both sides."""

    def test_prepare_and_approve_is_a_violation(self) -> None:
        """The same user prepares and approves."""
        report = check_sod([("u1", "إعداد"), ("u1", "اعتماد")])
        assert len(report.violations) == 1
        assert report.violations[0].first == "prepare"

    def test_separate_users_pass(self) -> None:
        """Two users, one role each."""
        assert check_sod([("u1", "إعداد"), ("u2", "اعتماد")]).violations == ()

    def test_an_unknown_role_stays_undetermined(self) -> None:
        """A client role that matches nothing is reported, not mapped by guess."""
        report = check_sod([("u1", "مراجع داخلي")])
        assert report.undetermined == (("u1", "مراجع داخلي"),)
        assert report.violations == ()

    def test_the_english_key_is_accepted(self) -> None:
        """The declared English key maps to itself."""
        assert map_role("prepare") == "prepare"

    def test_the_matrix_is_declared_and_overridable(self) -> None:
        """A caller can apply a different matrix."""
        report = check_sod([("u1", "إعداد"), ("u1", "اعتماد")], conflicts=())
        assert report.violations == ()
        assert report.matrix == ()

    def test_the_defaults_are_the_five_declared_roles(self) -> None:
        """The five roles and six conflicting pairs are the declared defaults."""
        assert len(DEFAULT_ROLES) == 5
        assert len(DEFAULT_CONFLICTS) == 6
        assert UNDETERMINED == "غير محدد"

    def test_the_report_is_json_ready(self) -> None:
        """Violations and undetermined roles come out together."""
        payload = check_sod([("u1", "إعداد"), ("u1", "اعتماد"), ("u2", "غير معروف")]).to_dict()
        assert payload["violations"][0]["user"] == "u1"
        assert payload["undetermined"] == [["u2", "غير معروف"]]
