"""The theme contract: tokens must not change one byte of what shipped."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from omni.ui import theme, token_lint, tokens, viz_theme

#: Re-based once, on purpose: the font stack changed. The old stack named
#: "Noto Sans Arabic", a system family this build never ships; it now names
#: "IBM Plex Sans Arabic", which omni.ui.fonts loads into Qt. Every colour, size
#: and spacing token is untouched - the digest moved because the sheet asks for
#: a face that exists.
LIGHT_SHA256 = "791ca30444689f84145377c9de67295dc239af23e539c31201822f2a6a0a2d8c"
DARK_SHA256 = "81fc9c3387806ffb804f4b2f91ff9e6fa9a1f25bd20985f69e7751325c48021a"


def digest(text: str) -> str:
    """The sha256 of one stylesheet, so a drift is one comparison."""
    return hashlib.sha256(text.encode()).hexdigest()


def test_the_light_stylesheet_is_byte_identical_to_the_shipped_one() -> None:
    assert digest(theme.stylesheet(theme.light_theme())) == LIGHT_SHA256


def test_the_dark_stylesheet_is_byte_identical_to_the_shipped_one() -> None:
    assert digest(theme.stylesheet(theme.dark_theme())) == DARK_SHA256


def test_the_contrast_numbers_did_not_move() -> None:
    light = theme.contrast_report(theme.light_theme())
    dark = theme.contrast_report(theme.dark_theme())
    assert round(light["foreground_on_background"], 2) == 17.4
    assert round(light["muted_on_background"], 2) == 6.0
    assert round(dark["foreground_on_background"], 2) == 15.35
    assert round(dark["accent_text_on_background"], 2) == 9.82


def test_high_contrast_clears_aaa_for_body_text() -> None:
    report = theme.contrast_report(theme.high_contrast_theme())
    assert report["foreground_on_background"] >= 7.0
    assert report["muted_on_background"] >= 4.5
    assert report["accent_text_on_background"] >= 4.5


@pytest.mark.parametrize("name", ["light", "dark", "high_contrast"])
def test_every_theme_loads_from_json(name: str) -> None:
    loaded = tokens.load_tokens(name)
    assert loaded.name == name
    assert set(loaded.resolved) >= {"background", "surface", "foreground", "muted", "accent"}
    assert all(value.startswith("#") for value in loaded.resolved.values())


def test_the_token_files_carry_every_group() -> None:
    payload = json.loads((tokens.TOKEN_DIR / "typography.json").read_text(encoding="utf-8"))
    assert set(payload) == {
        "type",
        "space",
        "radius",
        "size",
        "elevation",
        "motion",
        "font",
    }
    assert payload["font"]["tabular_numerals"] == "tnum"


def test_no_hardcoded_colour_or_pixel_survives_in_the_ui_package() -> None:
    assert token_lint.find_hardcoded() == []


def test_a_pixel_size_in_a_note_is_allowed_and_in_code_is_not(tmp_path: Path) -> None:
    """A note may quote the numbers the code must not carry. Code may not."""
    quiet = tmp_path / "quiet.py"
    quiet.write_text(
        "# رأس 75px بالعنوان، وحد #e91e63 حوالين الشبكة.\n"
        "def fit() -> None:\n"
        '    """الصف ارتفاعه 26px ثابت."""\n'
        "    return None\n",
        encoding="utf-8",
    )
    loud = tmp_path / "loud.py"
    loud.write_text(
        'label.setStyleSheet("padding: 75px")\nCOLOUR = "#e91e63"\n',
        encoding="utf-8",
    )
    assert token_lint.scan(quiet) == []
    assert [entry.split(":")[0] for entry in token_lint.scan(loud)] == ["loud.py", "loud.py"]


def test_the_chart_theme_comes_from_the_same_tokens() -> None:
    assert viz_theme.chart_theme("dark").dark_mode is True
    assert viz_theme.chart_theme("light").direction == "rtl"
