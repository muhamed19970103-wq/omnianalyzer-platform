"""Settings file: roles, conflicts and planted rates without touching code."""

from __future__ import annotations

import json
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
