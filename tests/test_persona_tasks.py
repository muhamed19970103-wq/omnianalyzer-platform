"""مهام الشخصيات: مهمة لكل شخصية، ومعيار بيقيس ناتج حقيقي وبيفشل لما يلزم."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from omni.personas import Criterion, PersonaTask, run_all, run_task, tasks
from omni.personas import tasks as build_tasks
from omni.samples.projects import SampleProject, list_projects
from omni.templates import PERSONAS, templates_for

DOCS = Path(__file__).resolve().parents[1] / "docs" / "OPEN-DEFECTS.md"


def test_every_persona_has_one_task() -> None:
    built = tasks()
    assert tuple(task.persona for task in built) == PERSONAS
    ids = [task.task_id for task in built]
    assert len(set(ids)) == len(ids)


def test_every_task_names_its_steps_and_its_sample() -> None:
    for task in tasks():
        assert task.steps, task.task_id
        assert task.title
        assert task.sample.project_id
        assert task.template.template_id
        assert task.checks, task.task_id


def test_a_persona_without_a_sample_says_which_sample_it_borrowed() -> None:
    """الشخصية اللي مالهاش عينة لازم تقول إنها على عينة تانية، مش تدّعي العكس."""
    by_persona = {task.persona: task for task in tasks()}
    samples = {project.persona for project in _sample_personas()}
    for persona, task in by_persona.items():
        if persona in samples:
            assert task.sample_note == "", persona
            assert task.sample.persona == persona, persona
        else:
            assert "مفيش عينة" in task.sample_note, persona


def _sample_personas() -> tuple[SampleProject, ...]:
    return list_projects()


def test_every_criterion_carries_the_number_it_measured() -> None:
    """معيار بلا رقم مقيس شهادة مش معيار."""
    for result in run_all():
        assert result.criteria, result.task.task_id
        for criterion in result.criteria:
            assert isinstance(criterion, Criterion)
            assert criterion.name.strip()
            assert any(character.isdigit() for character in criterion.detail), criterion.name


def test_the_runner_reports_its_own_time() -> None:
    for result in run_all():
        assert result.seconds >= 0
        payload = result.as_payload()
        assert payload["seconds"] >= 0
        assert payload["passed"] == all(item["passed"] for item in payload["criteria"])


def test_a_wrong_number_fails_its_criterion() -> None:
    """الضابط السالب: لو الإيراد غلط، المعيار لازم يفشل ويقول العدد."""
    frame = pd.DataFrame(
        {
            "الشهر": ["يناير"],
            "المنطقة": ["القاهرة"],
            "الصنف": ["أثاث"],
            "الكمية": [2],
            "السعر": [Decimal("100")],
            "الإيراد": [Decimal("999")],
        }
    )
    sample = SampleProject(
        project_id="broken",
        name="عينة مكسورة",
        description="",
        persona="مدير مبيعات",
        tables={"المبيعات": frame},
    )
    task = PersonaTask(
        task_id="sales-manager",
        persona="مدير مبيعات",
        title="اختبار الضابط السالب",
        steps=("افحص الإيراد",),
        template=templates_for("مدير مبيعات")[0],
        sample=sample,
        checks=tuple(
            check for check in _checks_for("sales-manager") if check.__name__ == "_revenue_matches"
        ),
    )
    result = run_task(task)
    assert not result.passed
    assert len(result.failed) == 1
    assert "1 صفًا" in result.failed[0].detail


def _checks_for(task_id: str) -> tuple[object, ...]:
    return next(task.checks for task in build_tasks() if task.task_id == task_id)


def test_the_filter_mismatches_are_written_down() -> None:
    """المهمة كشفت مرشحين على أعمدة مش موجودة؛ لازم يكونوا مسجلين كعيب مفتوح."""
    text = DOCS.read_text(encoding="utf-8")
    assert "DF-30" in text
    for field in ("درجة المخاطرة", "المنتج"):
        assert field in text, field


@pytest.mark.parametrize("persona", PERSONAS)
def test_each_persona_task_reaches_a_verdict(persona: str) -> None:
    """كل مهمة لازم توصل لقرار (عدّت أو فشلت) ومتعلّقش."""
    result = next(item for item in run_all() if item.task.persona == persona)
    assert result.criteria
    assert isinstance(result.passed, bool)
