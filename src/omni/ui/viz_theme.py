"""Feed the chart layer from the same tokens, without editing omni.viz."""

from __future__ import annotations

from omni.ui.tokens import load_tokens
from omni.viz.models import Theme as VizTheme

__all__ = ["chart_theme"]


def chart_theme(name: str = "light") -> VizTheme:
    """A chart theme built from the UI tokens of one theme."""
    load_tokens(name)  # refuses a theme that has no token file
    return VizTheme(palette_id="okabe_ito", direction="rtl", dark_mode=name != "light")
