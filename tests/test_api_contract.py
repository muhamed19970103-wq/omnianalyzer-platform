"""The Python API's contract: its names, what they do, and how they fail.

The point of naming entry points is that the names stay put. The first test here
holds the exact list, so a call cannot be added, renamed or dropped without the
API version moving with it.
"""

from __future__ import annotations

import pytest

from omni import api
from omni.api import (
    API_VERSION,
    api_surface,
    load_plugins,
    load_table,
    preview_file,
    profile_table,
    render_chart,
)
from omni.core.exceptions import OmniError

#: The published surface at API version 1. Changing this line means changing
#: ``API_VERSION``, and a script that pinned the version has to be told.
SURFACE = (
    "API_VERSION",
    "LoadedTable",
    "load_plugins",
    "load_table",
    "preview_file",
    "profile_table",
    "render_chart",
)


def test_the_api_version_is_declared() -> None:
    """A script has to be able to ask which API it is talking to."""
    assert API_VERSION >= 1
    assert api_surface() == {"api_version": API_VERSION, "names": sorted(SURFACE)}


def test_the_exported_names_are_exactly_the_contract() -> None:
    """No name slips into the API, and none disappears from it, unnoticed."""
    assert tuple(sorted(api.__all__)) == SURFACE


def test_load_profile_and_render_on_a_real_file(tmp_path) -> None:
    """One file goes through load, profile and a drawn chart, with one digest throughout."""
    table_file = tmp_path / "rows.csv"
    table_file.write_text("day,amount\n2026-01-01,10\n2026-01-02,20\n", encoding="utf-8")

    loaded = load_table(table_file)
    assert loaded.columns == ("day", "amount")
    assert loaded.row_count == 2
    assert len(loaded.sha256) == 64

    profile = profile_table(loaded)
    assert profile.rows == 2
    assert [column.name for column in profile.profiles] == ["day", "amount"]

    picture = tmp_path / "chart.png"
    spec = render_chart(loaded, x="day", y="amount", out=picture)
    assert picture.is_file()
    assert spec.data.dataset_hash == loaded.sha256
    assert spec.data.row_count == loaded.row_count


def test_a_missing_file_is_an_engine_error_not_a_python_one(tmp_path) -> None:
    """A script catches the engine's own error type, not whatever the disk raised."""
    with pytest.raises(OmniError):
        load_table(tmp_path / "nowhere.csv")


def test_preview_file_names_what_the_import_would_create(tmp_path) -> None:
    """The preview says what the file holds before anything is loaded."""
    table_file = tmp_path / "rows.csv"
    table_file.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    found = preview_file(table_file)
    assert found.columns == ("a", "b")
    assert found.row_count == 2


def test_load_plugins_hands_back_the_refusals_too(tmp_path) -> None:
    """An empty folder is not an error: it is a registry with nothing in it."""
    registry, refused = load_plugins(tmp_path)
    assert len(registry) == 0
    assert refused == ()


def test_a_chart_for_a_column_that_is_not_there_is_refused(tmp_path) -> None:
    """The same refusal the CLI gives, with the columns that do exist."""
    table_file = tmp_path / "rows.csv"
    table_file.write_text("day,amount\n2026-01-01,10\n", encoding="utf-8")
    loaded = load_table(table_file)
    with pytest.raises(ValueError, match="nope"):
        render_chart(loaded, x="nope", y="amount", out=tmp_path / "c.png")
