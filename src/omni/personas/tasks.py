"""مهمة واحدة لكل شخصية، ومعيار نجاح/فشل بيقيس ناتج حقيقي على بيانات العينة.

السجل (P17-20) طلب «Persona task scripts with pass/fail criteria»: سكربت مهمة
لكل شخصية، وكل سكربت بيقول معاييره قبل ما يشتغل، وبيرجّع لكل معيار «عدّى» أو
«فشل» ومعاه الرقم اللي شافه. مفيش معيار بلا قيمة مقيسة: التفصيل بيقول العدد
اللي اتحسب، فالفشل بيشرح نفسه من غير ما حد يعيد التشغيل.

المهمة بتشتغل على اللي موجود فعلًا في المنتج: قوالب `omni.templates` وبيانات
`omni.samples.projects`. الحساب بيتعمل على نفس الإطارات اللي المشروع بيفتحها،
فالمعيار بيمسك عيب حقيقي في البيانات أو في القالب، مش في نسخة موازية للاختبار.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pandas as pd

from omni.samples.projects import MONTHS, SampleProject, list_projects
from omni.templates import MARKS, PERSONAS, Template, templates_for, validate_design

__all__ = ["Criterion", "PersonaTask", "TaskResult", "run_all", "run_task", "tasks"]


@dataclass(frozen=True)
class Criterion:
    """معيار واحد: اسمه، نتيجته، والرقم اللي اتقاس."""

    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class PersonaTask:
    """مهمة شخصية واحدة: الخطوات اللي بتتنفذ، والقوالب والعينة اللي بتشتغل عليها."""

    task_id: str
    persona: str
    title: str
    steps: tuple[str, ...]
    template: Template
    sample: SampleProject
    sample_note: str = ""
    checks: tuple[Any, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class TaskResult:
    """ناتج تشغيل مهمة: كل معيار بنتيجته، والزمن المقيس."""

    task: PersonaTask
    criteria: tuple[Criterion, ...]
    seconds: float

    @property
    def passed(self) -> bool:
        """المهمة عدّت لما كل معاييرها تعدّي."""
        return all(criterion.passed for criterion in self.criteria)

    @property
    def failed(self) -> tuple[Criterion, ...]:
        """المعايير اللي فشلت، عشان التقرير يقولها بالاسم."""
        return tuple(criterion for criterion in self.criteria if not criterion.passed)

    def as_payload(self) -> dict[str, Any]:
        """الناتج كبيانات عادية، للتقرير أو للـJSON."""
        return {
            "task_id": self.task.task_id,
            "persona": self.task.persona,
            "title": self.task.title,
            "steps": list(self.task.steps),
            "sample": self.task.sample.project_id,
            "sample_note": self.task.sample_note,
            "seconds": round(self.seconds, 3),
            "passed": self.passed,
            "criteria": [
                {"name": item.name, "passed": item.passed, "detail": item.detail}
                for item in self.criteria
            ],
        }


def _sample_for(persona: str) -> tuple[SampleProject, str]:
    """عينة الشخصية، أو أقرب عينة مع سبب مكتوب.

    مش كل شخصية ليها عينة باسمها (محلل مالي ومراجع داخلي مالهمش عينة)، والسبب
    بيتكتب في التقرير بدل ما المهمة تدّعي إنها على بيانات الشخصية نفسها.
    """
    for project in list_projects():
        if project.persona == persona:
            return project, ""
    fallback = {"محلل مالي": "sales-sample", "مراجع داخلي": "ledger-sample"}
    wanted = fallback.get(persona)
    for project in list_projects():
        if project.project_id == wanted:
            return project, f"مفيش عينة باسم «{persona}»؛ المهمة على عينة «{project.name}»"
    raise KeyError(f"no sample project for persona {persona!r}")


def _table_of(sample: SampleProject) -> tuple[str, pd.DataFrame]:
    """الجدول الوحيد في العينة (كل عينة فيها جدول واحد)."""
    name = next(iter(sample.tables))
    return name, sample.tables[name]


def _design_is_valid(task: PersonaTask) -> Criterion:
    problems = validate_design(task.template.design)
    cards = len(task.template.design.get("cards", []))
    detail = (
        f"{cards} بطاقة، بلا مشاكل"
        if not problems
        else f"{cards} بطاقة، {len(problems)} مشكلة: {'؛ '.join(problems)}"
    )
    return Criterion("القالب بيعدّي `validate_design`", not problems, detail)


def _cards_are_drawable(task: PersonaTask) -> Criterion:
    cards = task.template.design.get("cards", [])
    unknown = [card.get("mark") for card in cards if card.get("mark") not in MARKS]
    detail = (
        f"{len(cards)} بطاقة، كلها أنواع معروفة" if not unknown else f"أنواع مش معروفة: {unknown}"
    )
    return Criterion("كل بطاقة في القالب ليها نوع رسم معروف", not unknown, detail)


def _filters_are_columns(task: PersonaTask) -> Criterion:
    """كل مرشح في القالب لازم يشاور على حقل موجود في جدول العينة."""
    name, frame = _table_of(task.sample)
    fields = [item.get("field") for item in task.template.design.get("filters", [])]
    missing = [field for field in fields if field not in frame.columns]
    detail = (
        f"{len(fields)} مرشح، كلهم على أعمدة في «{name}»"
        if not missing
        else (
            f"{len(fields)} مرشح، {len(missing)} حقل مش في «{name}»: {missing} "
            f"(الأعمدة: {list(frame.columns)})"
        )
    )
    return Criterion("مرشحات القالب بتشاور على أعمدة موجودة", not missing, detail)


def _revenue_matches(task: PersonaTask) -> Criterion:
    """الإيراد = الكمية × السعر في كل صف."""
    _, frame = _table_of(task.sample)
    wrong = 0
    for _, row in frame.iterrows():
        expected = Decimal(str(row["الكمية"])) * Decimal(str(row["السعر"]))
        if Decimal(str(row["الإيراد"])) != expected:
            wrong += 1
    detail = f"{len(frame)} صفًا، {wrong} صفًا الإيراد فيه مش الكمية × السعر"
    return Criterion("الإيراد = الكمية × السعر في كل صف", wrong == 0, detail)


def _stock_closes(task: PersonaTask) -> Criterion:
    """الرصيد الختامي = الافتتاحي + الوارد − المنصرف."""
    _, frame = _table_of(task.sample)
    wrong = 0
    for _, row in frame.iterrows():
        expected = row["الرصيد الافتتاحي"] + row["الوارد"] - row["المنصرف"]
        if row["الرصيد الختامي"] != expected:
            wrong += 1
    detail = f"{len(frame)} صفًا، {wrong} صفًا الرصيد الختامي فيه مش مطابق"
    return Criterion("الرصيد الختامي = الافتتاحي + الوارد − المنصرف", wrong == 0, detail)


def _documents_are_unique(task: PersonaTask) -> Criterion:
    """أرقام المستندات فريدة: التكرار معناه قيد متسجل مرتين."""
    _, frame = _table_of(task.sample)
    repeated = int(frame["المستند"].duplicated().sum())
    detail = f"{len(frame)} قيدًا، {repeated} رقم مستند مكرر"
    return Criterion("أرقام المستندات فريدة", repeated == 0, detail)


def _amounts_are_signed(task: PersonaTask) -> Criterion:
    """كل مبلغ موجب: السالب في الدفتر معناه قيد عكسي محتاج مراجعة."""
    _, frame = _table_of(task.sample)
    negatives = int((frame["المبلغ"] <= 0).sum())
    detail = f"{len(frame)} قيدًا، {negatives} قيدًا بمبلغ غير موجب"
    return Criterion("كل المبالغ في الدفتر موجبة", negatives == 0, detail)


def _quantities_are_not_negative(task: PersonaTask) -> Criterion:
    """الوارد والمنصرف مش سالبين: السالب معناه حركة معكوسة محتاجة مراجعة."""
    _, frame = _table_of(task.sample)
    negatives = int(((frame["الوارد"] < 0) | (frame["المنصرف"] < 0)).sum())
    detail = f"{len(frame)} صنفًا، {negatives} صنفًا فيه حركة سالبة"
    return Criterion("الوارد والمنصرف مش سالبين", negatives == 0, detail)


def _months_are_known(task: PersonaTask) -> Criterion:
    """كل شهر في الجدول من شهور العينة الستة."""
    name, frame = _table_of(task.sample)
    unknown = sorted({month for month in frame["الشهر"] if month not in MONTHS})
    detail = f"{frame['الشهر'].nunique()} شهرًا في «{name}»، مش معروف: {unknown}"
    return Criterion("كل الشهور من شهور العينة", not unknown, detail)


_CHECKS: dict[str, tuple[Any, ...]] = {
    "auditor-close": (
        _design_is_valid,
        _cards_are_drawable,
        _documents_are_unique,
        _amounts_are_signed,
    ),
    "analyst-growth": (_design_is_valid, _cards_are_drawable, _revenue_matches, _months_are_known),
    "reviewer-sample": (
        _design_is_valid,
        _cards_are_drawable,
        _documents_are_unique,
        _filters_are_columns,
    ),
    "stock-keeper": (
        _design_is_valid,
        _cards_are_drawable,
        _stock_closes,
        _quantities_are_not_negative,
    ),
    "sales-manager": (
        _design_is_valid,
        _cards_are_drawable,
        _revenue_matches,
        _filters_are_columns,
    ),
}

_TITLES = {
    "auditor-close": "إقفال شهري: افتح الدفتر، راجع المستندات، واطلع الداشبورد",
    "analyst-growth": "تحليل نمو: راجع الإيراد، واطلع داشبورد النمو",
    "reviewer-sample": "مراجعة داخلية: اختبر عينة من القيود وافتح داشبورد المراجعة",
    "stock-keeper": "جرد: طابق الرصيد الختامي وافتح داشبورد المخزون",
    "sales-manager": "مبيعات: راجع الإيراد حسب المنطقة وافتح داشبورد المبيعات",
}


def _task_id_for(persona: str) -> str:
    known = {
        "محاسب قانوني": "auditor-close",
        "محلل مالي": "analyst-growth",
        "مراجع داخلي": "reviewer-sample",
        "مدير مخزون": "stock-keeper",
        "مدير مبيعات": "sales-manager",
    }
    if persona not in known:
        raise KeyError(f"no persona task for {persona!r}; the register names the five personas")
    return known[persona]


def tasks() -> tuple[PersonaTask, ...]:
    """مهمة لكل شخصية، بنفس ترتيب `PERSONAS`."""
    built: list[PersonaTask] = []
    for persona in PERSONAS:
        task_id = _task_id_for(persona)
        sample, note = _sample_for(persona)
        template = templates_for(persona)[0]
        built.append(
            PersonaTask(
                task_id=task_id,
                persona=persona,
                title=_TITLES[task_id],
                steps=(
                    f"افتح عينة «{sample.name}» ({len(next(iter(sample.tables.values())))} صفًا)",
                    f"افتح قالب «{template.name}» واتأكد إن التصميم سليم",
                    "نفّذ فحص الشخصية على نفس بيانات العينة",
                    "ابلغ بالنتيجة: كل معيار عدّى ولا فشل، وبالرقم اللي اتقاس",
                ),
                template=template,
                sample=sample,
                sample_note=note,
                checks=_CHECKS[task_id],
            )
        )
    return tuple(built)


def run_task(task: PersonaTask) -> TaskResult:
    """نفّذ مهمة واحدة وارجع ناتج كل معيار مع الزمن."""
    started = time.perf_counter()
    criteria = tuple(check(task) for check in task.checks)
    return TaskResult(task=task, criteria=criteria, seconds=time.perf_counter() - started)


def run_all() -> tuple[TaskResult, ...]:
    """نفّذ مهام كل الشخصيات."""
    return tuple(run_task(task) for task in tasks())
