"""The single source of design values: colours, type, spacing, radius, motion."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from omni.viz.palettes import categorical

TOKEN_DIR = Path(__file__).parent / "tokens"
THEME_FILES = ("light.json", "dark.json", "high_contrast.json")

__all__ = ["TOKEN_DIR", "DesignTokens", "load_tokens", "token_names"]


def _resolve(value: str) -> str:
    """Resolve a palette reference like ``okabe_ito:1`` to its colour."""
    if ":" not in value:
        return value
    palette, index = value.split(":", 1)
    return categorical(palette, int(index))[0]


@dataclass(frozen=True)
class DesignTokens:
    """Every value a screen is painted with, loaded from JSON."""

    name: str
    color: dict[str, str]
    type: dict[str, dict[str, Any]]
    space: dict[str, int]
    radius: dict[str, int]
    size: dict[str, int]
    elevation: dict[str, int]
    motion: dict[str, int]
    font: dict[str, str]

    @property
    def resolved(self) -> dict[str, str]:
        """The colours with palette references turned into hex."""
        return {key: _resolve(value) for key, value in self.color.items()}


@lru_cache(maxsize=8)
def load_tokens(name: str = "light") -> DesignTokens:
    """Load one theme's tokens, with the shared metrics beside them."""
    metrics = json.loads((TOKEN_DIR / "typography.json").read_text(encoding="utf-8"))
    if name == "high_contrast":
        payload = json.loads((TOKEN_DIR / "high_contrast.json").read_text(encoding="utf-8"))
    else:
        payload = json.loads((TOKEN_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return DesignTokens(
        name=str(payload["name"]),
        color=dict(payload["color"]),
        type=dict(metrics["type"]),
        space=dict(metrics["space"]),
        radius=dict(metrics["radius"]),
        size=dict(metrics["size"]),
        elevation=dict(metrics["elevation"]),
        motion=dict(metrics["motion"]),
        font=dict(metrics["font"]),
    )


def token_names() -> tuple[str, ...]:
    """Every theme that ships tokens."""
    return ("light", "dark", "high_contrast")
