"""The template library: personas, designs, and the format they must obey."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from omni.templates import (
    DESIGN_VERSION,
    MARKS,
    PERSONAS,
    Template,
    as_payload,
    get_template,
    list_templates,
    personas,
    templates_for,
    validate_design,
)
from omni.ui.designer import DESIGN_VERSION as UI_DESIGN_VERSION
from omni.viz.models import MarkType

LIBRARY_DIR = Path(__file__).resolve().parents[1] / "src" / "omni" / "templates"


def test_the_library_is_not_empty() -> None:
    assert len(list_templates()) >= 5


def test_every_template_id_is_unique() -> None:
    ids = [template.template_id for template in list_templates()]
    assert len(set(ids)) == len(ids)


def test_every_persona_has_a_template() -> None:
    assert personas() == PERSONAS
    for persona in PERSONAS:
        assert templates_for(persona)


def test_every_template_validates() -> None:
    for template in list_templates():
        assert validate_design(template.design) == [], template.template_id


def test_every_template_is_at_the_current_design_version() -> None:
    assert DESIGN_VERSION == UI_DESIGN_VERSION == 1
    for template in list_templates():
        assert template.design["version"] == DESIGN_VERSION


def test_every_mark_is_one_the_renderer_knows() -> None:
    assert set(MARKS) == {mark.value for mark in MarkType}


def test_every_card_has_a_title_and_a_span_in_range() -> None:
    for template in list_templates():
        for card in template.design["cards"]:
            assert card["title"].strip(), template.template_id
            assert 1 <= card["span"] <= 12


def test_names_and_descriptions_are_arabic_and_not_empty() -> None:
    for template in list_templates():
        assert template.name.strip()
        assert template.description.strip()
        assert any("\u0600" <= letter <= "\u06ff" for letter in template.name)


def test_get_template_returns_the_asked_one() -> None:
    first = list_templates()[0]
    assert get_template(first.template_id) is first


def test_get_template_refuses_an_unknown_id() -> None:
    with pytest.raises(KeyError, match="no template"):
        get_template("لا-يوجد")


def test_templates_for_filters_by_persona() -> None:
    chosen = templates_for("محلل مالي")
    assert chosen
    assert all(template.persona == "محلل مالي" for template in chosen)
    assert templates_for("شخص لا يعمل هنا") == ()


def test_payloads_are_plain_json() -> None:
    payloads = as_payload()
    assert json.loads(json.dumps(payloads, ensure_ascii=False)) == payloads
    assert set(payloads[0]) == {"id", "name", "description", "persona", "tags", "design"}


def test_validate_design_catches_a_wrong_version() -> None:
    problems = validate_design({"version": 2, "cards": [], "filters": []})
    assert any("نسخة" in problem for problem in problems)


def test_validate_design_catches_a_bad_card() -> None:
    problems = validate_design(
        {
            "version": 1,
            "cards": [{"mark": "sparkline", "title": "x", "span": 40, "row": -1, "column": 0}],
            "filters": [{"low": 1}],
        }
    )
    assert any("نوع رسم" in problem for problem in problems)
    assert any("عرض" in problem for problem in problems)
    assert any("row" in problem for problem in problems)
    assert any("مرشح" in problem for problem in problems)


def test_validate_design_catches_missing_cards() -> None:
    assert validate_design({"version": 1, "cards": []}) != []


def test_the_library_imports_no_qt() -> None:
    for path in LIBRARY_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not any(alias.name.startswith("PySide6") for alias in node.names), path.name
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("PySide6"), path.name
                assert not node.module.startswith("omni.ui"), path.name


def test_a_template_can_be_built_by_hand() -> None:
    template = Template(
        template_id="trial",
        name="تجربة",
        description="وصف",
        persona="محاسب قانوني",
        design={
            "version": 1,
            "cards": [{"mark": "bar", "title": "ب", "span": 12, "row": 0, "column": 0}],
            "filters": [],
        },
    )
    assert validate_design(template.design) == []
    assert template.as_payload()["tags"] == []
