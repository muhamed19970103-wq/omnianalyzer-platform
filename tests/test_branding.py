"""White-label identity: what a build may call itself and what it may not."""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.branding import (
    ACCENT_MIN_CONTRAST,
    BrandConfig,
    BrandError,
    contrast_ratio,
    relative_luminance,
    validate_brand,
)


def test_black_on_white_is_the_maximum_ratio() -> None:
    assert contrast_ratio("#000000", "#FFFFFF") == 21.0


def test_the_same_colour_has_no_contrast() -> None:
    assert contrast_ratio("#777777", "#777777") == 1.0


def test_luminance_orders_dark_below_light() -> None:
    assert relative_luminance("#000000") == 0.0
    assert relative_luminance("#FFFFFF") == pytest.approx(1.0)
    assert relative_luminance("#808080") < relative_luminance("#C0C0C0")


def test_a_readable_brand_passes_and_reports_its_ratios() -> None:
    ratios = validate_brand(BrandConfig(name="مكتب المحاسب", accent="#1F6FEB"))
    assert set(ratios) == {"light", "dark"}
    assert ratios["light"] >= ACCENT_MIN_CONTRAST


def test_a_pale_accent_is_refused_with_the_ratio_in_the_message() -> None:
    with pytest.raises(BrandError, match="أقل من"):
        validate_brand(BrandConfig(name="x", accent="#FFFF00"))


def test_the_dark_theme_is_checked_on_its_own_surface() -> None:
    with pytest.raises(BrandError, match="سطح dark"):
        validate_brand(BrandConfig(name="x", accent="#1F6FEB", theme="dark"))
    ratios = validate_brand(BrandConfig(name="x", accent="#79B8FF", theme="dark"))
    assert ratios["dark"] >= ACCENT_MIN_CONTRAST


def test_a_broken_colour_is_refused() -> None:
    with pytest.raises(BrandError, match="لون غير صالح"):
        validate_brand(BrandConfig(name="x", accent="blue"))


def test_an_empty_name_is_refused() -> None:
    with pytest.raises(BrandError, match="اسم المنتج"):
        validate_brand(BrandConfig(name="   "))


def test_an_unsupported_locale_is_refused() -> None:
    with pytest.raises(BrandError, match="لغة غير مدعومة"):
        validate_brand(BrandConfig(name="x", locale="fr"))


def test_a_missing_logo_is_refused_and_a_real_one_passes(tmp_path: Path) -> None:
    missing = tmp_path / "logo.png"
    with pytest.raises(BrandError, match="الشعار غير موجود"):
        validate_brand(BrandConfig(name="x", logo=missing))
    missing.write_bytes(b"not really a png")
    assert validate_brand(BrandConfig(name="x", logo=missing))["light"] >= ACCENT_MIN_CONTRAST


def test_the_configuration_round_trips_as_plain_data() -> None:
    payload = BrandConfig(name="Omni", accent="#1F6FEB", locale="en", strings={"hi": "Hello"})
    assert payload.as_dict()["strings"] == {"hi": "Hello"}
    assert payload.as_dict()["logo"] is None
