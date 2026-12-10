"""A chip is a chip: the tone the widget sets is a rule the window's sheet carries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.ui import b_theme

THEME_DIR = Path(b_theme.THEME_DIR)
SHEETS = {
    "light": THEME_DIR / "omnianalyzer-b-light.qss",
    "dark": THEME_DIR / "omnianalyzer-b-dark.qss",
}
TONES = {
    "ok": "success_bg",
    "warn": "warning_bg",
    "bad": "danger_bg",
    "info": "info_bg",
    "plain": "bg_surface",
}


@pytest.mark.parametrize("mode", sorted(SHEETS))
@pytest.mark.parametrize("tone", sorted(TONES))
def test_every_tone_the_chip_sets_is_a_rule_in_the_sheet(mode: str, tone: str) -> None:
    sheet = SHEETS[mode].read_text(encoding="utf-8")
    assert f'QLabel#Badge[tone="{tone}"]' in sheet


@pytest.mark.parametrize("mode", sorted(SHEETS))
def test_each_tone_carries_its_own_mode_s_colour(mode: str) -> None:
    tokens = json.loads((THEME_DIR / "tokens.json").read_text(encoding="utf-8"))["color"][mode]
    sheet = SHEETS[mode].read_text(encoding="utf-8")
    for tone, token in TONES.items():
        start = sheet.index(f'QLabel#Badge[tone="{tone}"]')
        rule = sheet[start : sheet.index("}", start)]
        assert tokens[token].lower() in rule.lower(), (tone, token)
