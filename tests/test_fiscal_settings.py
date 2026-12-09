"""Per-project money settings: the law and the places belong to the project."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.settings import MoneySettings, SettingsError


def test_default_is_half_up_two_places() -> None:
    cfg = MoneySettings()
    assert cfg.law == "half_up"
    assert cfg.places == 2
    assert cfg.round("0.125") == Decimal("0.13")


def test_half_up_rounds_negative_away_from_zero() -> None:
    assert MoneySettings().round("-0.125") == Decimal("-0.13")


def test_a_project_can_choose_another_law() -> None:
    assert MoneySettings(law="half_even").round("0.125") == Decimal("0.12")
    assert MoneySettings(law="down").round("0.129") == Decimal("0.12")


def test_two_projects_with_different_settings_disagree_on_the_same_amount() -> None:
    assert MoneySettings(law="half_up").round("0.125") != MoneySettings(law="half_even").round(
        "0.125"
    )


def test_currency_places_override_the_default() -> None:
    cfg = MoneySettings(currency_places={"kwd": 3})
    assert cfg.round("1.23456", "KWD") == Decimal("1.235")
    assert cfg.round("1.23456", "EGP") == Decimal("1.23")


def test_unknown_law_is_refused() -> None:
    with pytest.raises(SettingsError):
        MoneySettings(law="banker")


def test_places_out_of_range_is_refused() -> None:
    with pytest.raises(SettingsError):
        MoneySettings(places=9)


def test_a_float_amount_is_refused() -> None:
    with pytest.raises(SettingsError):
        MoneySettings().round(0.1)


def test_settings_round_trip_through_json() -> None:
    cfg = MoneySettings(law="half_even", places=3, currency_places={"egp": 2})
    assert MoneySettings.from_json(cfg.to_json()) == MoneySettings(
        law="half_even", places=3, currency_places={"EGP": 2}
    )


def test_absent_block_means_defaults_and_unknown_key_is_refused() -> None:
    assert MoneySettings.from_dict(None) == MoneySettings()
    with pytest.raises(SettingsError):
        MoneySettings.from_dict({"law": "half_up", "banker": True})
