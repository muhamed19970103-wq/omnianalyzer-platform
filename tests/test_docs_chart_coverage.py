"""The coverage doc and the code say the same thing about the marks."""

from __future__ import annotations

import pathlib
import re

from omni.ui.designer import MARKS
from omni.viz.models import MarkType
from omni.viz.render import SUPPORTED_MARKS

DOC = pathlib.Path(__file__).resolve().parent.parent / "docs" / "chart-coverage.md"
ROW = re.compile(r"^\| `([a-z_]+)` \| [^|]* \| (✅|❌) \|", re.MULTILINE)


def rows() -> dict[str, bool]:
    """Every mark the doc's table names, and whether it says the gallery has it."""
    return {name: mark == "✅" for name, mark in ROW.findall(DOC.read_text(encoding="utf-8"))}


def test_the_doc_exists_where_the_other_coverage_docs_say_it_does() -> None:
    assert DOC.is_file()
    for name in ("DASH-COVERAGE.md", "phase13-coverage.md"):
        other = (DOC.parent / name).read_text(encoding="utf-8")
        assert "chart-coverage.md" in other, name


def test_the_table_names_every_mark_the_engine_renders() -> None:
    assert set(rows()) == {mark.value for mark in MarkType}
    assert {mark.value for mark in MarkType} == {mark.value for mark in SUPPORTED_MARKS}


def test_the_gallery_column_matches_the_gallery() -> None:
    gallery = {mark.value for mark, _label in MARKS}
    assert {name for name, present in rows().items() if present} == gallery


def test_the_doc_states_the_numbers_it_actually_has() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert f"**{len(MarkType)} مارك**" in text
    assert f"**{len(MARKS)}** منهم في جاليري المصمم" in text
    missing = sorted({mark.value for mark in MarkType} - {mark.value for mark, _ in MARKS})
    assert f"`{missing[0]}`" in text
