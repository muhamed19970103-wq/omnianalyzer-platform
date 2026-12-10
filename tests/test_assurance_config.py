"""Settings file: roles, conflicts and planted rates without touching code."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from omni.assurance.config import (
    AuditConfig,
    ConfigError,
    default_config,
    load_config,
    parse_config,
    save_config,
)
from omni.assurance.corpus import build_from_config, detection
from omni.assurance.journal import Entry, run_journal_tests
from omni.assurance.sod import check_sod_from_config

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "config/audit.default.json"


class TestRoundTrip:
    """The file written is the file read."""

    def test_the_shipped_default_file_loads(self) -> None:
        """The example file in the repository is valid and equals the defaults."""
        config = load_config(DEFAULT_FILE)
        assert config.roles == default_config().roles
        assert config.fraud_rates == default_config().fraud_rates
        assert config.weekend == (4, 5)

    def test_save_then_load_gives_the_same_config(self, tmp_path: Path) -> None:
        """A saved configuration comes back identical."""
        path = save_config(default_config(), tmp_path / "audit.json")
        assert load_config(path) == default_config()

    def test_a_missing_file_is_an_error(self, tmp_path: Path) -> None:
        """A missing settings file is not silently replaced by defaults."""
        with pytest.raises(ConfigError, match="not found"):
            load_config(tmp_path / "absent.json")

    def test_broken_json_is_an_error(self, tmp_path: Path) -> None:
        """A file that is not JSON is refused with the reason."""
        path = tmp_path / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ConfigError, match="not valid JSON"):
            load_config(path)


class TestValidation:
    """A file that cannot be applied is refused with the offending value named."""

    def test_an_unknown_fraud_type_is_refused(self) -> None:
        """A misspelled type would silently plant nothing."""
        with pytest.raises(ConfigError, match="unknown fraud type"):
            parse_config({"fraud_rates": {"unbalanced": 0.03, "typo": 0.01}})

    def test_a_rate_outside_zero_to_one_is_refused(self) -> None:
        """A rate of 1.5 would plant more items than exist."""
        with pytest.raises(ConfigError, match="between zero and one"):
            parse_config({"fraud_rates": {"unbalanced": 1.5}})

    def test_a_conflict_naming_an_unknown_role_is_refused(self) -> None:
        """A conflict must name a role that exists in the same file."""
        with pytest.raises(ConfigError, match="undeclared role"):
            parse_config({"conflicts": [["prepare", "audit"]]})

    def test_a_round_base_below_ten_is_refused(self) -> None:
        """A base below ten carries no meaning."""
        with pytest.raises(ConfigError, match="round_base"):
            parse_config({"round_base": 5})

    def test_a_bad_weekend_day_is_refused(self) -> None:
        """Weekdays are zero to six."""
        with pytest.raises(ConfigError, match="weekday numbers"):
            parse_config({"weekend": [4, 9]})


class TestAppliedToTheWork:
    """The loaded settings drive the checks, not the code defaults."""

    def test_the_sod_matrix_comes_from_the_file(self) -> None:
        """Removing the conflict from the file removes the violation."""
        config = parse_config({"conflicts": [["approve", "pay"]]})
        report = check_sod_from_config([("u1", "إعداد"), ("u1", "اعتماد")], config)
        assert report.violations == ()
        assert report.matrix == (("approve", "pay"),)

    def test_the_planted_rates_come_from_the_file(self) -> None:
        """A file with one rate plants only that type."""
        config = parse_config({"fraud_rates": {"round_amount": 0.10}})
        ledger = build_from_config(config, entries=100)
        assert set(ledger.truth) == {"round_amount"}
        assert len(ledger.truth["round_amount"]) == 10

    def test_a_custom_role_table_maps_the_clients_names(self) -> None:
        """A client role named in the file is mapped instead of being undetermined."""
        config = parse_config({"roles": {"مراجعة القيد": "approve", "إدخال القيد": "prepare"}})
        report = check_sod_from_config([("u1", "مراجعة القيد"), ("u1", "إدخال القيد")], config)
        assert report.undetermined == ()

    def test_the_config_is_json_ready(self) -> None:
        """The dict form is the file format."""
        payload = default_config().to_dict()
        assert json.loads(json.dumps(payload, ensure_ascii=False))["round_base"] == 1000
        assert isinstance(AuditConfig().roles, dict)


def test_detection_still_works_from_a_file_built_ledger() -> None:
    """A ledger built from the file is still measured by the detectors."""
    rows = detection(build_from_config(default_config()))["rows"]
    assert all(row["detection_rate"] == 1.0 for row in rows)


class TestJournalKnobs:
    """The two journal parameters the pack gained are declared in the file too."""

    def test_the_defaults_carry_no_approval_limit(self) -> None:
        """No declared limit means the split test does not run, and the file says so."""
        config = default_config()
        assert config.approval_limit is None
        assert config.reversal_window_days == 7
        assert config.to_dict()["approval_limit"] is None

    def test_a_limit_and_a_window_survive_the_round_trip(self, tmp_path: Path) -> None:
        """A decimal limit is written as text, so it comes back as the same decimal."""
        config = parse_config({"approval_limit": "25000.50", "reversal_window_days": 3})
        assert config.approval_limit == Decimal("25000.50")
        path = save_config(config, tmp_path / "audit.json")
        assert load_config(path).approval_limit == Decimal("25000.50")
        assert load_config(path).reversal_window_days == 3

    def test_a_limit_that_is_not_a_number_is_refused(self) -> None:
        """A word where a limit belongs is an error, not a zero."""
        with pytest.raises(ConfigError, match="not a number"):
            parse_config({"approval_limit": "خمسة آلاف"})

    def test_a_limit_of_zero_is_refused(self) -> None:
        """A limit of zero would call every line a split."""
        with pytest.raises(ConfigError, match="must be positive"):
            parse_config({"approval_limit": 0})

    def test_a_negative_window_is_refused(self) -> None:
        """A reversal cannot lag by a negative number of days."""
        with pytest.raises(ConfigError, match="cannot be negative"):
            parse_config({"reversal_window_days": -1})

    def test_the_config_feeds_the_journal_tests(self) -> None:
        """The declared limit reaches the rule that needs it."""
        config = parse_config({"approval_limit": "10000"})
        day = date(2026, 3, 2)
        posted = datetime(2026, 3, 2, 10, tzinfo=UTC)
        lines = [
            Entry("E1", "5100", day, posted, debit=Decimal("6000"), user="u1"),
            Entry("E2", "5100", day, posted, debit=Decimal("6000"), user="u1"),
        ]
        report = run_journal_tests(lines, approval_limit=config.approval_limit)
        assert report.by_code()["split_transaction"] == 1


class TestBusinessTimezone:
    """The zone the business hours are stated in is a declared, checked setting."""

    def test_a_declared_zone_is_kept_and_round_trips(self) -> None:
        """The file carries the zone, and it comes back as a real tzinfo."""
        config = parse_config({"business_tz": "Africa/Cairo"})
        assert config.business_tz == "Africa/Cairo"
        assert str(config.business_zone) == "Africa/Cairo"
        assert config.to_dict()["business_tz"] == "Africa/Cairo"

    def test_no_declared_zone_means_none(self) -> None:
        """Without a zone the machine's local clock is used, and that is stated."""
        assert parse_config({}).business_tz is None
        assert parse_config({}).business_zone is None

    def test_a_made_up_zone_is_refused(self) -> None:
        """A typo in the zone name is an error, not a silent fallback."""
        with pytest.raises(ConfigError, match="not a known timezone"):
            parse_config({"business_tz": "Africa/Cairoo"})
