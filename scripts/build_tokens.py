"""Build the file the screens read from the design's own token file.

``tokens.final.json`` is the design's file: one flat ``metrics`` block with a
name for every number. The screens were written against an older nested shape,
so this script derives that shape from the flat one and writes both into
``tokens.json``. One number, one name, and no number typed twice by hand: the
nested keys are read from the flat ones, never written out again.

Run it after the design file changes:  python scripts/build_tokens.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

THEME: Final[Path] = (
    Path(__file__).resolve().parents[1] / "src" / "omni" / "ui" / "assets" / "theme"
)
SOURCE: Final[Path] = THEME / "tokens.final.json"
TARGET: Final[Path] = THEME / "tokens.json"

# flat name in the design file -> (nested path in the file the screens read)
ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "titlebar_h": ("titlebar_height",),
    "ribbon_tabs_h": ("ribbon_tabs_height",),
    "ribbon_body_h": ("ribbon_height",),
    "project_bar_h": ("project_bar_height",),
    "steps_bar_h": ("steps_bar_height",),
    "kpi_strip_h": ("kpi_strip_height",),
    "kpi_card_h": ("kpi_card_height",),
    "kpi_card_3line_h": ("kpi_card_3line_height",),
    "card_header_h": ("card_header_height",),
    "card_header_two_line_h": ("card_header_two_line_height",),
    "table_footer_h": ("card_footer_height",),
    "status_bar_h": ("status_bar_height",),
    "sidebar_w": ("sidebar_width",),
    "sidebar_collapsed_w": ("sidebar_collapsed_width",),
    "section_tabs_h": ("section_tabs_height",),
    "line_px": ("line_height",),
    "table_header_h": ("table", "header_height"),
    "table_filter_row_h": ("table", "filter_row_height"),
    "table_row_h": ("table", "row_height"),
    "table_total_row_h": ("table", "total_row_height"),
    "table_cell_padding_x": ("table", "cell_padding_x"),
    "row_with_chip_h": ("table", "row_with_chip_height"),
    "row_two_line_h": ("table", "row_two_line_height"),
    "grid_line_w": ("table", "grid_width"),
    "col_index_w": ("columns", "index"),
    "col_account_code_w": ("columns", "account_code"),
    "col_account_name_min_w": ("columns", "account_name"),
    "col_amount_w": ("columns", "amount"),
    "col_center_w": ("columns", "center"),
    "col_pct_w": ("columns", "percent"),
    "col_source_w": ("columns", "source"),
    "col_status_w": ("columns", "status"),
    "icon_sm": ("icon", "sm"),
    "icon_md": ("icon", "md"),
    "icon_lg": ("icon", "lg"),
    "toast_w": ("toast", "width"),
    "toast_edge_w": ("toast", "border_width"),
    "toast_radius": ("toast", "radius"),
    "kpi_card_gap": ("kpi_strip", "card_gap"),
}


def _put(target: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    """Write one value at a nested path, creating the blocks it needs."""
    node = target
    for key in path[:-1]:
        node = node.setdefault(key, {})
    node[path[-1]] = value


def build(source: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """The design file, plus the nested names the screens read.

    A colour the design file no longer names but a stylesheet still reads is
    kept from ``previous``: dropping it turns a missing token into a crash on
    the first paint. The design's value always wins where both name a colour.
    """
    # The file the screens read keeps its own structure; only what the design
    # owns (its colours and its named numbers) is taken from the design file.
    data = dict(previous) if previous is not None else dict(source)
    data["meta"] = source.get("meta", data.get("meta", {}))
    # The type scale is the design's too: reading it from the previous file kept
    # every font size frozen at whatever it was the first time, so a size the
    # design changed never reached a screen.
    if "typography" in source:
        data["typography"] = source["typography"]
    if previous is not None:
        colours = dict(source["color"])
        for mode, values in (previous.get("color") or {}).items():
            merged = dict(values)
            merged.update(colours.get(mode, {}))
            colours[mode] = merged
        data["color"] = colours
    flat = dict(source["metrics"])
    nested: dict[str, Any] = {}
    for flat_name, path in ALIASES.items():
        if flat_name not in flat:
            raise SystemExit(f"the design file has no metric named {flat_name!r}")
        _put(nested, path, flat[flat_name])
    # The px scale the stylesheets read is kept from the file it came from: the
    # design names a spacing scale, not the pixel steps a stylesheet indexes by.
    if previous is not None and "px" in (previous.get("metrics") or {}):
        nested["px"] = previous["metrics"]["px"]
    else:
        nested["px"] = {key: value for key, value in source["space"].items() if key.isdigit()}
    nested["window"] = {
        "min_width": int(flat["window_min"].split("x")[0]),
        "min_height": int(flat["window_min"].split("x")[1]),
        "default": [int(part) for part in flat["window_default"].split("x")],
    }
    # Names the design file does not carry: they were in the file the screens
    # already read, and dropping them would break a widget that reads them.
    legacy: dict[str, Any] = {
        "grid": 4,
        "border_width": 1,
        "focus_ring_width": 2,
        "badge": {"radius": 3, "padding_x": 5, "font": 9},
        "table": {"pinned_shadow_width": 1},
    }
    for key, value in legacy.items():
        if isinstance(value, dict):
            block = nested.setdefault(key, {})
            for inner, inner_value in value.items():
                block.setdefault(inner, inner_value)
        else:
            nested.setdefault(key, value)
    # Flat names stay, so a screen can read one name for one number.
    for key, value in flat.items():
        nested.setdefault(key, value)
    data["metrics"] = nested
    data["metrics_source"] = "tokens.final.json"
    return data


def main() -> int:
    """Read the design file, write the file the screens read, and say so."""
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    previous = json.loads(TARGET.read_text(encoding="utf-8")) if TARGET.exists() else None
    built = build(source, previous)
    TARGET.write_text(json.dumps(built, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {TARGET.relative_to(THEME.parents[3])} from {SOURCE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
